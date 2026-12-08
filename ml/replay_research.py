"""Replay frozen teacher/person/verifier outputs through the production lecture policy."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from classpulse.calibration import CameraCalibration
from classpulse.detectors import Frame,Prediction
from classpulse.fusion import Fusion
from classpulse.session import Session
from classpulse.tracking import intersection_over_union
from classpulse.intelligence import RoleIntelligenceConfig
from ml.accuracy import validate


class CacheDetector:
    def __init__(self, rows, key, threshold, verifier=False):
        self.rows,self.key,self.threshold,self.verifier=rows,key,threshold,verifier
        self.requests=0

    def predict(self, frame):
        row=self.rows[frame.identifier]
        pred=[p for p in row[self.key] if p['confidence']>=self.threshold]
        if self.verifier and any(p['confidence']<.8 for p in pred):
            self.requests+=1
            secondary=row['verifier_predictions']
            pred=[p for p in pred if p['confidence']>=.8 or any(
                s['confidence']>=.6 and intersection_over_union(s['box'],p['box'])>=.5 for s in secondary)]
        label='person' if self.key=='person_predictions' else 'teacher'
        return [Prediction(frame.identifier,frame.timestamp,tuple(p['box']),self.key,'cache',label,
                           p['confidence'],'offline replay') for p in pred]


def replay(data,variant,threshold=.6,nms=.6,role_profile: RoleIntelligenceConfig | None = None,
           behavioral_diagnostics: bool = False):
    validate(data)
    rows=data['frames']
    if len({f['recording'] for f in rows})!=1:
        raise ValueError('Replay one complete lecture per cache')
    primary=CacheDetector(rows,'teacher_predictions',threshold,variant['verifier'])
    person=CacheDetector(rows,'person_predictions',.5) if variant['person'] else None
    geom=CameraCalibration.from_dict(data['calibration']) if data.get('calibration') else None
    calibration_digest=(hashlib.sha256(json.dumps(geom.to_dict(),sort_keys=True,separators=(',',':')).encode()).hexdigest()
                        if geom else None)
    fusion=Fusion(primary,person,cadence=1,nms=nms,measurement_mode="cached_replay",
                  configuration={"variant":variant,"threshold":threshold,"nms_iou":nms,
                                 "role_profile":role_profile.mode if role_profile else "baseline",
                                 "calibration_sha256":calibration_digest,
                                 "camera_id":data.get('camera_id'),
                                 "calibration_id":data.get('calibration_id'),
                                 "behavioral_diagnostics":behavioral_diagnostics,
                                 "cache_manifest_digest":data.get("manifest_digest")},
                  sampling_period=data["period"],model_checksum=data.get("checksum"))
    frames=(Frame(i,r['timestamp'],SimpleNamespace(shape=(r['height'],r['width'],3)))
            for i,r in enumerate(rows))
    with TemporaryDirectory() as tmp:
        session=Session(Path(tmp),data['duration'],data['period'],fusion,geometry=geom,
                        tracking=variant['tracking'],contextual_role=variant['context'],model='cached outputs',
                        role_intelligence_config=role_profile,
                        role_profile_id=role_profile.mode if role_profile else "baseline",
                        camera_id=data.get('camera_id'),
                        calibration_id=data.get('calibration_id'),
                        behavioral_diagnostics=behavioral_diagnostics)
        snapshot=session.run(frames)
        events=session.ledger.events(session.id)
    truth=data.get('lecture_truth',{})
    results={}
    for key in ('start_status','end_status','criterion'):
        results[key+'_correct']=snapshot[key]==truth[key] if key in truth else None
    results['presence_ratio_error']=abs(snapshot['presence_ratio']-truth['presence_ratio']) if 'presence_ratio' in truth else None
    for kind in ('entry','exit'):
        pred=[e for e in events if e['event_type']==kind]
        expected=truth.get(kind)
        if expected is not None:
            remaining=list(expected)
            errors=[]
            for event in pred:
                if not remaining: break
                nearest=min(remaining,key=lambda t:abs(t-event['source_timestamp']))
                delta=abs(nearest-event['source_timestamp'])
                if delta<=5:
                    errors.append(delta)
                    remaining.remove(nearest)
            results[kind]=dict(false=len(pred)-len(errors),missed=len(remaining),
                               matched_mae=sum(errors)/len(errors) if errors else None)
    states={'correct':0,'false_presence':0,'false_absence':0,'unknown':0}
    for f in rows:
        state=next((i['state'] for i in snapshot['intervals'] if i['start']<=f['timestamp']<i['end']),None)
        if state not in ('present','absent'): states['unknown']+=1
        elif (state=='present')==bool(f['teacher_boxes']): states['correct']+=1
        else: states['false_presence' if state=='present' else 'false_absence']+=1
    known=len(rows)-states['unknown']
    return dict(**results,frames=states,known_frame_accuracy=states['correct']/known if known else None,
                role_profile=role_profile.mode if role_profile else "baseline",
                role_confirmed_at=snapshot.get("role_confirmed_at"),
                first_teacher_observation=snapshot.get("first_teacher_observation"),
                role_decision=snapshot.get("role_decision"),
                event_count=len(events),
                event_types=sorted(e.get("event_type", "unknown") for e in events),
                unknown_seconds=snapshot['totals']['unknown'],no_data_seconds=snapshot['totals']['no_data'],
                performance=snapshot.get('performance'),
                behavioral_evidence=snapshot.get('behavioral_evidence'),
                verifier_requests=primary.requests,report_delays=[r['generated_at']-r['event_at'] for r in snapshot['reports']],
                reports=snapshot['reports'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cache',type=Path)
    p.add_argument('--threshold',type=float,required=True,help='Explicit detector candidate threshold for this replay reference')
    p.add_argument('--nms',type=float,required=True,help='Explicit detector NMS IoU for this replay reference')
    p.add_argument('--variants',nargs='+',default=list('ABCDEF'))
    p.add_argument('--config',type=Path,default=Path('configs/research/experiments.json'))
    p.add_argument('--role-profile',choices=('baseline','temporal_conservative','temporal_spatial'),default='baseline')
    p.add_argument('--behavioral-diagnostics',action='store_true',
                   help='Compute bounded image-space track summaries without role fusion')
    a=p.parse_args()
    data=json.loads(a.cache.read_text())
    if data['split']!='validation': p.error('Compare designs on validation only')
    variants=json.loads(a.config.read_text())['ablations']
    role_data=json.loads((Path(__file__).resolve().parents[1]/'configs'/'role_intelligence_profiles.json').read_text())
    role_profile=RoleIntelligenceConfig(**role_data['profiles'][a.role_profile])
    print(json.dumps({key:replay(data,variants[key],a.threshold,a.nms,role_profile,
                                a.behavioral_diagnostics) for key in a.variants},indent=2))


if __name__=='__main__': main()

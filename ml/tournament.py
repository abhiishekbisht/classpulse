"""Compare operating points only on an identical reviewed external cohort."""
import argparse
import json
from pathlib import Path
from ml.accuracy import analyze,digest


def compare(caches,threshold,nms):
    reference=None
    results={}
    for data in caches:
        if data.get('training_overlap')!='cleared' or not data.get('overlap_evidence'):
            raise ValueError('Document provenance clearance against model training sources first')
        result=analyze(data,threshold,nms)
        cohort=digest([data['split'],data['version'],sorted([
            {k:v for k,v in f.items() if k not in ('teacher_predictions','role_present','person_predictions','verifier_predictions')}
            for f in data['frames']],key=lambda f:f['id'])])
        if reference is not None and reference!=cohort:
            raise ValueError('Cohort or annotations differ')
        reference=cohort
        model=(data['model'],data['model_version'],data['checksum'])
        key='/'.join(model)
        if key in results: raise ValueError('Duplicate model entry')
        results[key]={k:result[k] for k in ('detection','frame_detector','conditions','role','calibration')}
    return dict(cohort=reference,threshold=threshold,nms=nms,models=results)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('cache',type=Path,nargs='+')
    p.add_argument('--threshold',type=float,required=True)
    p.add_argument('--nms',type=float,required=True)
    a=p.parse_args()
    print(json.dumps(compare([json.loads(f.read_text()) for f in a.cache],a.threshold,a.nms),indent=2))

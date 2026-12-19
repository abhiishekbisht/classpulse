"""Analyze cached pixel-xyxy predictions without loading a detector."""
import argparse
from collections import Counter, defaultdict
import hashlib
import html
import json
import math
from pathlib import Path
from statistics import mean
from typing import Any, TypedDict

from classpulse.tracking import intersection_over_union as iou


class DetectionMetrics(TypedDict):
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float | None
    f1: float | None


class AnalysisMetrics(TypedDict):
    detection: DetectionMetrics
    conditions: dict[str, DetectionMetrics]
    frame_detector: dict[str, int]
    role: dict[str, int]
    role_coverage: float | None
    role_metrics: dict[str, float | dict[str, int] | None]
    calibration: dict[str, Any]
    errors: dict[str, list[dict[str, Any]]]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                                     separators=(',', ':')).encode()).hexdigest()


def validate(data):
    if not data.get('version') or data['split'] not in {'train','validation','test'} or not data['frames']:
        raise ValueError('Expected a versioned, nonempty, single-split cache')
    seen = set()
    for frame in data['frames']:
        key = frame['id']
        if key in seen or not key or not frame.get('recording'):
            raise ValueError('Frames need unique IDs and recording identifiers')
        seen.add(key)
        if frame.get('reviewed') is not True or frame.get('teacher_boxes') is None:
            raise ValueError(f'{key}: exhaustive teacher annotation required')
        if not frame['teacher_boxes'] and frame.get('verified_absent') is not True:
            raise ValueError(f'{key}: empty labels need explicit absence review')
        if frame['teacher_boxes'] and frame.get('verified_absent'):
            raise ValueError(f'{key}: contradictory teacher labels')
        for b in frame['teacher_boxes']+[p['box'] for p in frame['teacher_predictions']]:
            x,y,r,s = b
            if not all(map(math.isfinite,b)) or not (0<=x<r<=frame['width'] and 0<=y<s<=frame['height']):
                raise ValueError(f'{key}: invalid pixel xyxy box')
        if any(not 0<=p['confidence']<=1 for p in frame['teacher_predictions']):
            raise ValueError(f'{key}: invalid confidence')


def adjudicate(frame, threshold, nms):
    """Greedy confidence-ordered NMS followed by one-to-one matching at IoU .5."""
    gt = frame['teacher_boxes']
    used, kept, rows = set(), [], []
    for p in sorted(frame['teacher_predictions'],key=lambda p:-p['confidence']):
        box, score = p['box'],p['confidence']
        if score < threshold or any(iou(box,k)>nms for k in kept):
            continue
        kept.append(box)
        overlaps = [iou(box,b) for b in gt]
        overlap, index = max(((o,i) for i,o in enumerate(overlaps) if i not in used),default=(0,None))
        if overlap >= .5:
            kind = 'tp'
            used.add(index)
        elif max(overlaps,default=0)>=.5:
            kind = 'duplicate'
        elif max(overlaps,default=0)>=.1:
            kind = 'localization'
        else:
            kind = 'background'
        rows.append(dict(kind=kind,confidence=score,box=box,gt=index if kind=='tp' else None))
    for i,box in enumerate(gt):
        if i not in used:
            tags = []
            if (box[2]-box[0])*(box[3]-box[1]) < 32**2:
                tags.append('small_native_pixels')
            if i in frame.get('occluded_gt_indices',[]):
                tags.append('annotated_occlusion')
            rows.append(dict(kind='fn',gt=i,box=box,tags=tags))
    return rows


def summary(rows) -> DetectionMetrics:
    n = Counter(r['kind'] for r in rows)
    tp,fn = n['tp'],n['fn']
    fp = len(rows)-tp-fn
    ratio = lambda a,b: a/b if b else None
    return DetectionMetrics(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                            f1=ratio(2*tp, 2*tp+fp+fn))


def calibration(rows):
    pairs = [(r['confidence'],int(r['kind']=='tp')) for r in rows if r['kind']!='fn']
    bins = []
    for i in range(10):
        sample = [(s,y) for s,y in pairs if min(9,int(10*s))==i]
        if sample:
            bins.append(dict(lower=i/10,count=len(sample),score=mean(s for s,_ in sample),
                             observed=mean(y for _,y in sample)))
    return dict(count=len(pairs),bins=bins,brier=mean((s-y)**2 for s,y in pairs) if pairs else None,
                ece=sum(b['count']*abs(b['observed']-b['score']) for b in bins)/len(pairs) if pairs else None)


def analyze(data, threshold=.6, nms=.6) -> AnalysisMetrics:
    validate(data)
    if not 0<=threshold<=1 or not 0<=nms<=1:
        raise ValueError('Invalid operating point')
    conditions, details, raw = defaultdict(list),{},[]
    confusion = Counter()
    available = Counter()
    for frame in data['frames']:
        rows = adjudicate(frame,threshold,nms)
        details[frame['id']] = rows
        for tag in set(frame.get('conditions',[])):
            conditions[tag].extend(rows)
        raw.extend(adjudicate(frame,0,nms))
        present = bool(frame['teacher_boxes'])
        detected = any(r['kind']!='fn' for r in rows)
        confusion[{(True,True):'tp',(False,True):'fp',(True,False):'fn',(False,False):'tn'}[present,detected]]+=1
        state = frame.get('role_present')
        if state is not None and type(state) is not bool:
            raise ValueError('role_present must be boolean or null')
        available['unknown' if state is None else 'correct' if state==present else 'incorrect']+=1
    total_frames = len(details)
    known_role = total_frames - available['unknown']
    selective_role_acc = (available['correct'] / known_role) if known_role else None
    overall_role_acc = (available['correct'] / total_frames) if total_frames else None
    decision_cov = (known_role / total_frames) if total_frames else None
    return AnalysisMetrics(
        detection=summary([r for rows in details.values() for r in rows]),
        conditions={tag:summary(rows) for tag,rows in conditions.items()},
        frame_detector=dict(confusion),
        role=dict(available),
        role_coverage=decision_cov,
        role_metrics=dict(
            selective_accuracy=selective_role_acc,
            decision_coverage=decision_cov,
            correct_over_all_frames=overall_role_acc,
            abstained_frames=available['unknown'],
            known_frames=known_role,
            total_frames=total_frames,
            frame_counts=dict(confusion),
        ),
        calibration=calibration(raw),
        errors=details,
    )


def sweep(data, config):
    if data['split']!='validation':
        raise ValueError('Operating-point selection requires validation recordings')
    candidates = []
    for t in config['confidence']:
        for n in config['nms']:
            r = analyze(data,t,n)
            candidates.append(dict(threshold=t,nms=n,**r['detection'],negative_frame_fp=r['frame_detector'].get('fp',0)))
    eligible=[c for c in candidates if c['recall'] is not None and c['recall']>=config['min_recall']
              and c['negative_frame_fp']<=config['max_negative_frame_fp']]
    return dict(candidates=candidates,detector_shortlist=sorted(eligible,key=lambda c:-(c['f1'] or 0)))


def review_page(data, result, root):
    from urllib.parse import quote
    def panel(frame, boxes):
        path=(root/frame['image']).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError('Review image missing or outside image root')
        shapes=''.join(f'<rect x="{x}" y="{y}" width="{r-x}" height="{s-y}" fill="none" stroke="lime" stroke-width="2"/>' for x,y,r,s in boxes)
        return f'<svg width="420" viewBox="0 0 {int(frame["width"])} {int(frame["height"])}"><image width="100%" height="100%" href="{html.escape(path.as_uri(),quote=True)}"/>{shapes}</svg>'
    parts=['<!doctype html><meta charset="utf-8"><title>Local detection review</title><h1>Ground truth / predictions</h1>']
    for f in data['frames']:
        rows=result['errors'][f['id']]
        parts.extend([f'<h2>{html.escape(f["id"])}</h2>',panel(f,f['teacher_boxes']), panel(f,[r['box'] for r in rows if r['kind']!='fn']),
                      '<p>'+html.escape(', '.join(r['kind'] for r in rows))+'</p>'])
    return ''.join(parts)


def mine(data, result):
    if data['split']!='train':
        raise ValueError('Mining is restricted to the training pool')
    return [dict(id=f['id'],recording=f['recording'],source_version=data['version'],
                 frame_digest=digest(f),conditions=f.get('conditions',[]),decision='pending',reason='',
                 errors=[r for r in result['errors'][f['id']] if r['kind'] not in ('fn','tp')])
            for f in data['frames'] if any(r['kind'] not in ('fn','tp') for r in result['errors'][f['id']])]


def release(data, queue, version):
    eligible={r['id']:r for r in mine(data,analyze(data))}
    frames={f['id']:f for f in data['frames']}
    accepted=[]
    for row in queue:
        if row['decision']=='accept':
            key=row['id']
            if key not in eligible or not row['reason'].strip() or eligible[key]['frame_digest']!=row['frame_digest']:
                raise ValueError('Unreviewed, duplicate or stale candidate')
            del eligible[key]
            accepted.append(dict(frame=frames[key],review_reason=row['reason']))
    return dict(version=version,parent=data['version'],split='train',accepted=accepted)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['analyze','sweep','mine','release','visual'])
    p.add_argument('cache',type=Path)
    p.add_argument('--config',type=Path,default=Path('configs/research/experiments.json'))
    p.add_argument('--queue',type=Path)
    p.add_argument('--version')
    p.add_argument('--images',type=Path)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    data=json.loads(args.cache.read_text())
    result=analyze(data)
    if args.action=='sweep':
        result=sweep(data,json.loads(args.config.read_text())['operating_points'])
    elif args.action=='mine':
        result=mine(data,result)
    elif args.action=='release':
        if not args.version or not args.queue: p.error('Supply --version and --queue')
        result=release(data,json.loads(args.queue.read_text()),args.version)
    elif args.action=='visual':
        if not args.images: p.error('Supply --images')
        result=review_page(data,result,args.images)
    with args.out.open('x') as out:
        out.write(result if isinstance(result,str) else json.dumps(result,indent=2,allow_nan=False))


if __name__=='__main__':
    main()

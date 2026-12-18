"""CPU-only evaluation of annotated JSON predictions at an operating point."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean
from .tracking import intersection_over_union


def divide(n, d):
    return n/d if d else None


def evaluate(frames, threshold=.6, nms=.6, match_iou=.5, *, profile_digest=None):
    counts = Counter()
    confusion = Counter()
    for frame in frames:
        gt = list(frame['teacher_boxes'])
        present = bool(gt)
        candidates = sorted(frame['teacher_predictions'], key=lambda p: -p['confidence'])
        kept = []
        for row in candidates:
            if row['confidence'] < threshold or any(intersection_over_union(row['box'], box) > nms for box in kept):
                continue
            kept.append(row['box'])
            overlap, idx = max(((intersection_over_union(row['box'], box), i) for i, box in enumerate(gt)), default=(0,-1))
            if idx >= 0 and overlap >= match_iou:
                gt.pop(idx)
                counts['tp'] += 1
            else:
                counts['fp'] += 1
        counts['fn'] += len(gt)
        decision = frame.get('teacher_present')
        if decision is None:
            confusion['unknown'] += 1
        elif type(decision) is bool:
            confusion[{(True, True):'tp',(False,True):'fp',(True,False):'fn',(False,False):'tn'}[present,decision]] += 1
        else:
            raise ValueError('teacher_present must be boolean or null')
    tp, fp, fn = (counts[k] for k in ('tp','fp','fn'))
    sens = divide(confusion['tp'], confusion['tp']+confusion['fn'])
    spec = divide(confusion['tn'], confusion['tn']+confusion['fp'])
    total = len(frames)
    abstained = confusion['unknown']
    known = sum(confusion.values()) - abstained
    correct = confusion['tp'] + confusion['tn']
    selective_acc = divide(correct, known)
    decision_cov = divide(known, total)
    overall_acc = divide(correct, total)
    return dict(
        detections=dict(tp=tp,fp=fp,fn=fn,precision=divide(tp,tp+fp),recall=divide(tp,tp+fn),
                        f1=divide(2*tp,2*tp+fp+fn)),
        confusion=dict(confusion),
        frame_counts=dict(
            tp=confusion['tp'],
            tn=confusion['tn'],
            fp=confusion['fp'],
            fn=confusion['fn'],
            abstained=abstained,
            total=total,
        ),
        abstained_frames=abstained,
        total_frames=total,
        coverage=decision_cov,
        decision_coverage=decision_cov,
        accuracy=selective_acc,
        selective_accuracy=selective_acc,
        correct_over_all_frames=overall_acc,
        profile_digest=profile_digest,
        sensitivity=sens,
        specificity=spec,
        balanced_accuracy=mean((float(sens), float(spec))) if sens is not None and spec is not None else None,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('annotations', type=Path)
    parser.add_argument('--sweep', action='store_true')
    args = parser.parse_args()
    data = json.loads(args.annotations.read_text())
    if args.sweep and data['split'] != 'validation':
        parser.error('Threshold sweeps require validation annotations')
    thresholds = [.3,.5,.6,.7,.9] if args.sweep else [.6]
    nms_values = [.4,.6,.8] if args.sweep else [.6]
    print(json.dumps([dict(confidence=t,nms=n,metrics=evaluate(data['frames'],t,n))
                      for t in thresholds for n in nms_values],indent=2))


if __name__ == '__main__':
    main()

"""Prepare teacher-only YOLO data; preserve source files and record exclusions."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import shutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def locate(root, split):
    for alias in (('val', 'valid', 'validation') if split == 'val' else (split,)):
        for im, lab in ((root/'images'/alias, root/'labels'/alias), (root/alias/'images', root/alias/'labels')):
            if im.is_dir() and lab.is_dir():
                return im, lab
    return None


def geometry(fields, tolerance=0.0):
    """Validate normalized xywh; clip only small, explicitly allowed overshoots."""
    if len(fields) != 4:
        raise ValueError('expected four box coordinates')
    x, y, w, h = map(float, fields)
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        raise ValueError('nonfinite or nonpositive geometry')
    a, b, c, d = x-w/2, y-h/2, x+w/2, y+h/2
    overshoot = max(0.0, -a, -b, c-1, d-1)
    if overshoot > tolerance + 1e-10:
        raise ValueError(f'out-of-frame geometry (overshoot={overshoot:.8g})')
    a, b, c, d = max(0., a), max(0., b), min(1., c), min(1., d)
    if c <= a or d <= b:
        raise ValueError('empty clipped box')
    return ((a+c)/2, (b+d)/2, c-a, d-b), overshoot > 1e-10


def normalize(root, config, out, negatives, clip_tolerance=0.0):
    source = yaml.safe_load(config.read_text())
    names = source['names']
    names = {int(k): str(v).strip().lower() for k, v in (enumerate(names) if isinstance(names, list) else names.items())}
    ids = {k for k, v in names.items() if v == 'teacher'}
    if len(ids) != 1:
        raise ValueError(f'Exactly one explicit teacher class required: {names}')
    if out.exists():
        raise ValueError(f'Output exists; use a fresh path: {out}')
    rows, counts, seen, used, errors, issues = [], {}, {}, set(), [], []
    for split in ('train', 'val', 'test'):
        count = counts[split] = Counter()
        pair = locate(root, split)
        if pair is None:
            continue
        im, lab = pair
        for path in sorted(im.rglob('*')):
            if not path.is_file() or path.suffix.lower() not in EXT:
                continue
            count['source_images'] += 1
            rel = path.relative_to(im)
            label = lab/rel.with_suffix('.txt')
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if sha in seen and seen[sha] != split:
                errors.append(f'Cross-split duplicate {path}')
                continue
            seen[sha] = split
            if not label.is_file():
                count['missing_label_excluded'] += 1
                continue
            targets, bad = [], False
            for number, line in enumerate(label.read_text().splitlines(), 1):
                if not line.strip():
                    continue
                parts = line.split()
                record = {'split': split, 'image': str(rel), 'label': str(label), 'line': number, 'raw': line}
                try:
                    k = float(parts[0])
                    if not math.isfinite(k) or not k.is_integer() or int(k) not in names:
                        raise ValueError('unknown class ID')
                    k = int(k)
                except (ValueError, IndexError) as exc:
                    bad = True
                    issues.append({**record, 'action': 'quarantine_image', 'reason': str(exc)})
                    continue
                record['class'] = names[k]
                if k not in ids:
                    try:
                        geometry(parts[1:], 1e-5)
                    except ValueError as exc:
                        count['invalid_non_teacher_boxes_ignored'] += 1
                        issues.append({**record, 'action': 'ignore_non_teacher_box', 'reason': str(exc)})
                    continue
                try:
                    box, clipped = geometry(parts[1:], clip_tolerance)
                    target = '0 ' + ' '.join(f'{v:.12g}' for v in box)
                    targets.append(target)
                    if clipped:
                        count['teacher_boxes_clipped'] += 1
                        issues.append({**record, 'action': 'clip_teacher_box', 'corrected': target})
                except ValueError as exc:
                    bad = True
                    issues.append({**record, 'action': 'quarantine_image', 'reason': str(exc)})
            if bad:
                count['invalid_annotation_images_excluded'] += 1
                continue
            if not targets and sha not in negatives:
                count['unverified_negative_excluded'] += 1
                continue
            if sha in used:
                count['duplicate_excluded'] += 1
                continue
            used.add(sha)
            count['positive' if targets else 'verified_negative'] += 1
            count['teacher_boxes'] += len(targets)
            rows.append((split, path, sha, targets))
    if errors:
        raise ValueError('\n'.join(errors[:30])+f'\nTotal cross-split duplicate errors: {len(errors)}. Resolve before preparing.')
    if any(not counts[s]['positive'] for s in ('train', 'val')):
        raise ValueError('Both train and val need teacher examples; inspect source layout and splits.')
    out.mkdir(parents=True)
    for split, path, sha, targets in rows:
        name = sha+path.suffix.lower()
        im, lab = out/'images'/split/name, out/'labels'/split/(sha+'.txt')
        im.parent.mkdir(parents=True, exist_ok=True)
        lab.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, im)
        lab.write_text('\n'.join(targets)+ ('\n' if targets else ''))
    cfg = {'path': str(out.resolve()), 'train': 'images/train', 'val': 'images/val', 'names': {0: 'teacher'}}
    if (out/'images/test').is_dir():
        cfg['test'] = 'images/test'
    (out/'data.yaml').write_text(yaml.safe_dump(cfg, sort_keys=False))
    report = {'source': str(root), 'source_classes': names, 'clip_tolerance': clip_tolerance,
              'splits': {k: dict(v) for k, v in counts.items()}, 'annotation_issue_count': len(issues),
              'warning': 'Clipping counts include inspected boxes even if the image was later excluded. Exact duplicate check only; audit classroom/session splits, near duplicates, image integrity, teacher label completeness and verified negatives before training or claiming accuracy.'}
    (out/'preparation.json').write_text(json.dumps(report, indent=2))
    (out/'annotation_issues.json').write_text(json.dumps(issues, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--yaml', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--verified-negatives', type=Path)
    p.add_argument('--approved', action='store_true')
    p.add_argument('--clip-tolerance', type=float, default=0.0, help='Maximum normalized edge overshoot to clip; 0.005 is 0.5%% of image dimension')
    a = p.parse_args()
    if not a.approved:
        p.error('Review source and label semantics first')
    if not a.out.resolve().is_relative_to((ROOT/'private-data').resolve()):
        p.error('Output must be inside private-data/')
    if not 0 <= a.clip_tolerance <= 0.01:
        p.error('clip tolerance must be between 0 and 0.01')
    neg = set(a.verified_negatives.read_text().split()) if a.verified_negatives else set()
    normalize(a.root, a.yaml, a.out, neg, a.clip_tolerance)

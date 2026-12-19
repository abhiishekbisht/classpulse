"""Audit a locally obtained, authorized YOLO detection dataset without rewriting labels.
Example: python ml/audit_dataset.py --root private-data/sources/omr --approved
Assumes images/{train,val,test}, labels/{train,val,test}, data.yaml.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import math
import re
import zipfile
import yaml


IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def _iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    area = max(0, min(ax2, bx2)-max(ax1, bx1)) * max(0, min(ay2, by2)-max(ay1, by1))
    union = (ax2-ax1)*(ay2-ay1) + (bx2-bx1)*(by2-by1) - area
    return area/union if union else 0.0


def _parse_label(text, names):
    """Return parsed rows and typed defects without treating blanks as negatives."""
    rows, errors = [], []
    for number, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        parts = raw.split()
        try:
            if len(parts) != 5:
                raise ValueError('expected exactly five YOLO detection fields')
            class_value = float(parts[0])
            if not math.isfinite(class_value) or not class_value.is_integer():
                raise ValueError('class ID must be a finite integer')
            class_id = int(class_value)
            if class_id not in names:
                raise ValueError(f'class ID {class_id} is not configured')
            x, y, w, h = map(float, parts[1:])
            if not all(math.isfinite(v) for v in (x, y, w, h)):
                raise ValueError('non-finite coordinates')
            if w <= 0 or h <= 0:
                raise ValueError('width and height must be positive')
            if not (0 <= x <= 1 and 0 <= y <= 1 and x-w/2 >= -1e-5 and y-h/2 >= -1e-5
                    and x+w/2 <= 1+1e-5 and y+h/2 <= 1+1e-5):
                raise ValueError('box exceeds normalized image bounds')
            rows.append({'line': number, 'class_id': class_id, 'class_name': names[class_id],
                         'xywh': [x, y, w, h], 'canonical': (class_id, x, y, w, h)})
        except (ValueError, OverflowError) as exc:
            errors.append({'line': number, 'raw': raw, 'reason': str(exc)})
    return rows, errors


def _dhash(image):
    """64-bit difference hash; used only to propose human-review candidates."""
    from PIL import ImageOps
    small = ImageOps.exif_transpose(image).convert('L').resize((9, 8))
    pixels = list(small.tobytes())
    value = 0
    for y in range(8):
        row = pixels[y*9:(y+1)*9]
        for x in range(8):
            value = (value << 1) | int(row[x] > row[x+1])
    return value


def _chunks(value):
    return tuple((value >> shift) & 0xff for shift in range(56, -1, -8))


def audit_integrity(root: Path, source_archive: Path | None = None, source_yaml: Path | None = None):
    """Deep read-only integrity audit, extending the legacy audit's report shape."""
    from PIL import Image, ImageOps
    root = Path(root).resolve()
    config = yaml.safe_load((root/'data.yaml').read_text())
    configured = config['names']
    names = {int(k): str(v) for k, v in (enumerate(configured) if isinstance(configured, list) else configured.items())}
    teacher_ids = [i for i, name in names.items() if str(name).strip().lower() == 'teacher']
    teacher_id = teacher_ids[0] if len(teacher_ids) == 1 else None
    if source_yaml is None:
        candidate = root.parents[2]/'private-data'/'downloads'/'scb5-fixed.yaml'
        source_yaml = candidate if candidate.is_file() else None
    source_names = names
    if source_yaml:
        source_config = yaml.safe_load(Path(source_yaml).read_text())
        raw_names = source_config.get('names', {})
        source_names = {int(k): str(v) for k, v in (enumerate(raw_names) if isinstance(raw_names, list) else raw_names.items())}
        source_teachers = [i for i, name in source_names.items() if name.strip().lower() == 'teacher']
        source_teacher_id = source_teachers[0] if len(source_teachers) == 1 else None
    else:
        source_teacher_id = teacher_id
    report = {'classes': names, 'splits': {}, 'issues': [], 'duplicate_pairs': [], 'duplicate_annotations': [], 'files': [],
              'warning': 'Image similarity candidates are heuristic and require review. Missing or empty labels are not evidence of teacher absence.'}
    split_hashes, decoded_hashes = {}, {}
    similarity_index = defaultdict(lambda: defaultdict(list))
    all_boxes = []
    source_name_by_sha = {}
    source_hash_groups = defaultdict(list)
    archive_summary = {'available': False, 'splits': {}, 'filename_groups': {}, 'prefix_overlap': [], 'source_name_match_rate': None}

    # The original archive is inspected read-only. It supplies names and original labels,
    # but its contents cannot prove that a filename prefix denotes a recording.
    if source_archive and Path(source_archive).is_file():
        archive_summary['available'] = True
        aroot = None
        with zipfile.ZipFile(source_archive) as archive:
            image_entries = [i for i in archive.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMAGE_EXT]
            all_archive_labels = {i.filename for i in archive.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() == '.txt'}
            if image_entries:
                aroot = Path(image_entries[0].filename).parts[0]
            source_groups = defaultdict(lambda: defaultdict(set))
            archive_image_paths = defaultdict(set)
            archive_label_paths = defaultdict(set)
            for label_path in all_archive_labels:
                path_parts = Path(label_path).parts
                if len(path_parts) >= 4 and path_parts[1] == 'labels' and path_parts[2] in ('train', 'val', 'test'):
                    archive_label_paths[path_parts[2]].add(label_path)
            for info in image_entries:
                parts = Path(info.filename).parts
                if len(parts) < 4 or parts[1] != 'images' or parts[2] not in ('train', 'val', 'test'):
                    continue
                split, fname = parts[2], parts[-1]
                raw = archive.read(info)
                digest = hashlib.sha256(raw).hexdigest()
                source_name_by_sha.setdefault(digest, []).append({'split': split, 'name': fname})
                source_hash_groups[digest].append({'split': split, 'name': fname})
                label_name = str(Path(parts[0])/'labels'/split/(Path(fname).stem+'.txt'))
                try:
                    label_text = archive.read(label_name).decode('utf-8')
                    rows, errors = _parse_label(label_text, source_names)
                except KeyError:
                    label_text, rows, errors = None, [], []
                raw_teacher_lines = []
                if label_text is not None and source_teacher_id is not None:
                    for raw_line in label_text.splitlines():
                        fields = raw_line.split()
                        try:
                            cls_value = float(fields[0])
                            if cls_value.is_integer() and int(cls_value) == source_teacher_id:
                                raw_teacher_lines.append(' '.join(fields))
                        except (ValueError, IndexError):
                            pass
                summary = archive_summary['splits'].setdefault(split, Counter())
                summary['images'] += 1
                summary['image_bytes'] += len(raw)
                archive_image_paths[split].add(str(Path(parts[0])/'images'/split/fname))
                if label_text is None:
                    summary['missing_labels'] += 1
                    continue
                summary['label_files'] += 1
                summary['empty_labels'] += int(not label_text.strip())
                summary['raw_annotations'] += len([x for x in label_text.splitlines() if x.strip()])
                summary['invalid_annotations'] += len(errors)
                canonical_rows = [tuple(round(v, 12) for v in row['canonical']) for row in rows]
                summary['unique_annotations'] += len(set(canonical_rows))
                summary['exact_duplicate_rows'] += len(canonical_rows)-len(set(canonical_rows))
                if source_teacher_id is not None:
                    summary['teacher_images'] += int(bool(raw_teacher_lines))
                    summary['teacher_annotation_rows'] += len(raw_teacher_lines)
                    summary['teacher_unique_annotation_rows'] += len(set(raw_teacher_lines))
                    summary['teacher_exact_duplicate_rows'] += len(raw_teacher_lines)-len(set(raw_teacher_lines))
                    summary['teacher_boxes'] += len(raw_teacher_lines)
                    summary['valid_teacher_boxes'] += sum(r['class_id'] == source_teacher_id for r in rows)
                    summary['invalid_teacher_annotation_rows'] += sum(
                        issue['raw'] is not None and issue['raw'].split()[0] == str(source_teacher_id) for issue in errors)
                    summary['unknown_teacher_negative_candidates'] += int(not raw_teacher_lines)
                stem = Path(fname).stem
                match = re.fullmatch(r'(\d+)_(\d+)', stem)
                if match:
                    source_groups[match.group(1)][split].add(int(match.group(2)))
                for issue in errors:
                    if sum(x.get('kind') == 'invalid_source_annotation' and x.get('split') == split for x in report['issues']) < 50:
                        report['issues'].append({'source': 'archive', 'split': split, 'file': fname,
                                                 'line': issue['line'], 'severity': 'high', 'kind': 'invalid_source_annotation',
                                                 'description': issue['reason']})
            for split, counts in list(archive_summary['splits'].items()):
                counts['orphan_labels'] = len(archive_label_paths[split] - {
                    str(Path(image.replace('/images/', '/labels/')).with_suffix('.txt'))
                    for image in archive_image_paths[split]})
                counts['human_verified_teacher_negatives'] = 0
                archive_summary['splits'][split] = dict(counts)
            train_prefixes = {p for p, by_split in source_groups.items() if by_split.get('train')}
            val_prefixes = {p for p, by_split in source_groups.items() if by_split.get('val')}
            archive_summary['filename_groups'] = {
                'train_prefixed_groups': len(train_prefixes), 'val_prefixed_groups': len(val_prefixes),
                'train_numeric_only_images': sum(1 for i in image_entries if '/images/train/' in i.filename and re.fullmatch(r'\d+', Path(i.filename).stem)),
                'val_numeric_only_images': sum(1 for i in image_entries if '/images/val/' in i.filename and re.fullmatch(r'\d+', Path(i.filename).stem)),
                'prefix_semantics': 'inferred from filename only; unverified as recording IDs'
            }
            archive_summary['prefix_overlap'] = sorted(train_prefixes & val_prefixes)
            archive_summary['exact_duplicate_image_groups'] = [
                {'sha256': digest, 'files': refs} for digest, refs in source_hash_groups.items() if len(refs) > 1]
            report['provenance'] = {'source_archive': str(Path(source_archive).name), 'archive_root': aroot,
                                    'archive_entries': len(archive.infolist()), 'source_metadata': 'downloaded YAML declares 8 classes; source permission status must be checked in configs/sources.json'}

    expected_image_exts = IMAGE_EXT
    for split in ('train', 'val', 'test'):
        image_dir, label_dir = root/'images'/split, root/'labels'/split
        images = sorted(p for p in image_dir.rglob('*') if p.is_file() and p.suffix.lower() in expected_image_exts) if image_dir.exists() else []
        label_paths = sorted(p for p in label_dir.rglob('*.txt') if p.is_file()) if label_dir.exists() else []
        label_set = set(label_paths)
        matched = set()
        counts = Counter()
        class_counts = Counter()
        label_row_seen = defaultdict(set)
        split_hashes[split] = defaultdict(list)
        decoded_hashes[split] = defaultdict(list)
        for image_path in images:
            rel = image_path.relative_to(root).as_posix()
            try:
                with image_path.open('rb') as stream:
                    file_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            except OSError as exc:
                counts['unreadable_files'] += 1
                report['issues'].append({'split': split, 'file': rel, 'severity': 'high', 'kind': 'unreadable_file', 'description': str(exc)})
                continue
            label_path = label_dir/image_path.relative_to(image_dir).with_suffix('.txt')
            label_rows, label_errors = [], []
            label_text = None
            if label_path.is_file():
                matched.add(label_path)
                try:
                    label_text = label_path.read_text(encoding='utf-8')
                    label_rows, label_errors = _parse_label(label_text, names)
                except (OSError, UnicodeError) as exc:
                    label_errors = [{'line': None, 'raw': None, 'reason': f'label unreadable: {exc}'}]
            else:
                counts['missing_labels'] += 1
                report['issues'].append({'split': split, 'file': rel, 'severity': 'high', 'kind': 'missing_label',
                                         'description': 'No matching label file; teacher absence is unknown.'})
            if label_text is not None:
                counts['label_files'] += 1
                counts['empty_labels'] += int(not label_text.strip())
                counts['raw_annotations'] += len([line for line in label_text.splitlines() if line.strip()])
                counts['invalid_annotations'] += len(label_errors)
                exact_duplicates = 0
                for row in label_rows:
                    canonical = tuple(round(v, 12) for v in row['canonical'])
                    if canonical in label_row_seen[rel]:
                        exact_duplicates += 1
                    label_row_seen[rel].add(canonical)
                    class_counts[row['class_name']] += 1
                    if row['class_id'] == teacher_id:
                        x, y, w, h = row['xywh']
                        all_boxes.append({'split': split, 'x': x, 'y': y, 'w': w, 'h': h,
                                          'area': w*h, 'file': rel})
                counts['unique_annotations'] += len(label_row_seen[rel])
                counts['exact_duplicate_rows'] += exact_duplicates
                counts['teacher_boxes'] += sum(row['class_id'] == teacher_id for row in label_rows)
                counts['teacher_images'] += int(any(row['class_id'] == teacher_id for row in label_rows))
                counts['empty_teacher_labels'] += int(not any(row['class_id'] == teacher_id for row in label_rows))
                xyxy = []
                teacher_rows = []
                for row in label_rows:
                    if row['class_id'] == teacher_id:
                        teacher_rows.append(row)
                        x, y, w, h = row['xywh']
                        xyxy.append((x-w/2, y-h/2, x+w/2, y+h/2))
                for i, box in enumerate(xyxy):
                    for offset, other in enumerate(xyxy[i+1:], start=i+1):
                        overlap = _iou(box, other)
                        if overlap >= .5:
                            counts['overlapping_teacher_pairs_iou_0_5'] += 1
                        if overlap >= .95:
                            counts['near_duplicate_teacher_pairs_iou_0_95'] += 1
                            if tuple(round(v, 12) for v in teacher_rows[i]['xywh']) != tuple(round(v, 12) for v in teacher_rows[offset]['xywh']):
                                counts['nonidentical_near_duplicate_teacher_pairs_iou_0_95'] += 1
                seen_rows = set()
                for row in label_rows:
                    canonical = tuple(round(v, 12) for v in row['canonical'])
                    if canonical in seen_rows:
                        report['duplicate_annotations'].append({'split': split, 'file': rel, 'line': row['line'],
                            'class_id': row['class_id'], 'xywh': row['xywh'], 'type': 'exact_duplicate_row'})
                    seen_rows.add(canonical)
                for issue in label_errors:
                    report['issues'].append({'split': split, 'file': rel, 'line': issue['line'], 'severity': 'high',
                                             'kind': 'invalid_annotation', 'description': issue['reason'], 'raw': issue['raw']})
                if exact_duplicates:
                    report['issues'].append({'split': split, 'file': rel, 'severity': 'high', 'kind': 'exact_duplicate_annotation_rows',
                                             'description': f'{exact_duplicates} duplicate annotation row(s) repeat within this image.'})
                if any(_iou(a, b) >= .95 for i, a in enumerate(xyxy) for b in xyxy[i+1:]):
                    report['issues'].append({'split': split, 'file': rel, 'severity': 'high', 'kind': 'near_duplicate_teacher_boxes',
                                             'description': 'Teacher boxes overlap at IoU >= 0.95; inspect for duplicated labels.'})
                elif any(_iou(a, b) >= .5 for i, a in enumerate(xyxy) for b in xyxy[i+1:]):
                    report['issues'].append({'split': split, 'file': rel, 'severity': 'medium', 'kind': 'overlapping_teacher_boxes',
                                             'description': 'Teacher boxes overlap at IoU >= 0.5; may be valid, review visually.'})
            try:
                with Image.open(image_path) as im:
                    im.load()
                    width, height = im.size
                    decoded = ImageOps.exif_transpose(im).convert('RGB')
                    decoded_digest = hashlib.sha256(f'{decoded.width}x{decoded.height}:'.encode() + decoded.tobytes()).hexdigest()
                    dhash = _dhash(im)
                counts['decoded_images'] += 1
                dimensions = report.setdefault('_dimensions', defaultdict(Counter))
                dimensions[split][f'{width}x{height}'] += 1
                if decoded_digest != file_digest:
                    # Distinct cryptographic domains are expected; this branch only records the decoded digest below.
                    pass
            except Exception as exc:
                counts['corrupted_images'] += 1
                report['issues'].append({'split': split, 'file': rel, 'severity': 'high', 'kind': 'corrupted_image', 'description': str(exc)})
                width = height = None
                decoded_digest = None
                dhash = None
            record = {'split': split, 'file': rel, 'sha256': file_digest, 'label_file': label_path.relative_to(root).as_posix() if label_text is not None else None,
                      'source_name': None, 'width': width, 'height': height,
                      'teacher_boxes': sum(row['class_id'] == teacher_id for row in label_rows),
                      'annotation_rows': len([line for line in label_text.splitlines() if line.strip()]) if label_text is not None else None,
                      'invalid_annotations': len(label_errors), 'dhash64': f'{dhash:016x}' if dhash is not None else None}
            sources = source_name_by_sha.get(file_digest, [])
            source_record = next((s for s in sources if s['split'] == split), sources[0] if sources else None)
            if source_record:
                record['source_name'] = source_record['name']
            report['files'].append(record)
            split_hashes[split][file_digest].append(rel)
            if decoded_digest:
                decoded_hashes[split][decoded_digest].append(rel)
            if dhash is not None:
                # Eight 8-bit blocks guarantee a shared block for Hamming distance <= 7.
                candidate_ids = set()
                for chunk_idx, chunk in enumerate(_chunks(dhash)):
                    candidate_ids.update(similarity_index[split][(chunk_idx, chunk)])
                global_index = similarity_index['_all']
                for chunk_idx, chunk in enumerate(_chunks(dhash)):
                    candidate_ids.update(global_index.get((chunk_idx, chunk), ()))
                if len(candidate_ids) > 2500:
                    counts['similarity_candidate_overflow_images'] += 1
                else:
                    for candidate in candidate_ids:
                        other = report['files'][candidate]
                        prior = int(other['dhash64'], 16)
                        distance = (dhash ^ prior).bit_count()
                        if distance <= 4:
                            cross = other['split'] != split
                            pair = {'a': other['file'], 'a_split': other['split'], 'b': rel, 'b_split': split,
                                    'dhash_hamming': distance, 'kind': 'suspected_perceptual_cross_split' if cross else 'suspected_perceptual_within_split'}
                            report['duplicate_pairs'].append(pair)
                            counts['suspected_perceptual_cross_split_pairs' if cross else 'suspected_perceptual_within_split_pairs'] += 1
                chunks = _chunks(dhash)
                current_index = len(report['files'])-1
                for chunk_idx, chunk in enumerate(chunks):
                    similarity_index[split][(chunk_idx, chunk)].append(current_index)
                    similarity_index['_all'][(chunk_idx, chunk)].append(current_index)

        orphans = [p for p in label_paths if p not in matched]
        counts['orphan_labels'] = len(orphans)
        for path in orphans[:100]:
            report['issues'].append({'split': split, 'file': path.relative_to(root).as_posix(), 'severity': 'medium',
                                     'kind': 'orphan_label', 'description': 'Label file has no matching image.'})
        counts['images'] = len(images)
        counts['human_verified_teacher_negatives'] = 0
        counts['unknown_teacher_negative_candidates'] = counts['empty_teacher_labels'] + counts['missing_labels']
        size_categories = dict(Counter(
            'small' if b['area'] < .01 else 'medium' if b['area'] <= .10 else 'large'
            for b in all_boxes if b['split'] == split))
        report['splits'][split] = {
            'counts': dict(counts, size_categories_normalized_area=size_categories),
            'classes': dict(class_counts),
        }

    # Exact and decoded-pixel duplicates are confirmed; perceptual matches remain suspects.
    for split, groups in split_hashes.items():
        for digest, files in groups.items():
            if len(files) > 1:
                report['duplicate_pairs'].extend({'a': files[0], 'a_split': split, 'b': name, 'b_split': split,
                                                  'kind': 'confirmed_exact_file_duplicate', 'sha256': digest} for name in files[1:])
    all_file_hashes = defaultdict(list)
    all_decoded = defaultdict(list)
    for split in split_hashes:
        for digest, files in split_hashes[split].items():
            all_file_hashes[digest].extend((split, f) for f in files)
        for digest, files in decoded_hashes[split].items():
            all_decoded[digest].extend((split, f) for f in files)
    for digest, refs in all_file_hashes.items():
        splits = {s for s, _ in refs}
        if len(splits) > 1:
            for (a_split, a), (b_split, b) in [(refs[0], x) for x in refs[1:] if x[0] != refs[0][0]]:
                report['duplicate_pairs'].append({'a': a, 'a_split': a_split, 'b': b, 'b_split': b_split,
                                                  'kind': 'confirmed_exact_cross_split_duplicate', 'sha256': digest})
    decoded_duplicates = []
    decoded_duplicate_groups = []
    for digest, refs in all_decoded.items():
        if len(refs) > 1:
            group = {'pixel_sha256': digest, 'files': [{'split': s, 'file': f} for s, f in refs]}
            decoded_duplicate_groups.append(group)
            if len({s for s, _ in refs}) > 1:
                decoded_duplicates.append(group)
    report['decoded_pixel_duplicates'] = decoded_duplicates
    report['decoded_pixel_duplicate_groups'] = decoded_duplicate_groups

    # Source archive names are tied to processed images by SHA-256, not guesswork.
    matched_sources = sum(file['source_name'] is not None for file in report['files'])
    archive_summary['source_name_match_rate'] = matched_sources/len(report['files']) if report['files'] else None
    source_records = defaultdict(lambda: defaultdict(list))
    for record in report['files']:
        name = record['source_name']
        if name:
            match = re.fullmatch(r'(\d+)_(\d+)', Path(name).stem)
            if match:
                source_records[match.group(1)][record['split']].append(int(match.group(2)))
    source_train = {k for k, v in source_records.items() if v.get('train')}
    source_val = {k for k, v in source_records.items() if v.get('val')}
    archive_summary['processed_prefix_overlap'] = sorted(source_train & source_val)
    neighboring = []
    for prefix in source_train & source_val:
        train_frames = sorted(source_records[prefix]['train'])
        val_frames = sorted(source_records[prefix]['val'])
        for frame in val_frames:
            near = [x for x in train_frames if abs(x-frame) <= 5]
            for train_frame in near:
                neighboring.append({'prefix': prefix, 'train_frame': train_frame, 'val_frame': frame,
                                    'frame_distance': abs(train_frame-frame), 'kind': 'suspected_adjacent_source_frames'})
    archive_summary['neighboring_frame_pairs_within_5'] = neighboring
    report['source_archive'] = archive_summary
    report['manual_similarity_review'] = {
        'method': 'Manual side-by-side review of three cross-split candidates with dHash Hamming distance 2.',
        'pairs': [
            {'train_source_name': '151_001272.jpg', 'validation_source_name': '156_000882.jpg',
             'observation': 'Same broad room and board layout; visible slide/activity differs. Room or recording relationship is unverified.'},
            {'train_source_name': '1303031.jpg', 'validation_source_name': '1302015.jpg',
             'observation': 'Closely matching board, display, seating and presenter scene; suspected same lecture/session, but numeric filenames do not identify a verified recording.'},
            {'train_source_name': '1303028.jpg', 'validation_source_name': '1302014.jpg',
             'observation': 'Closely matching room, board content and presenter view; suspected same lecture/session, but source identity remains unverified.'}
        ],
        'classification': 'suspected recording or room similarity; not confirmed recording-level leakage'
    }
    report['distribution'] = {'teacher_box_area_definition': {'small': 'normalized box area < 0.01',
                         'medium': '0.01 <= normalized box area <= 0.10', 'large': 'normalized box area > 0.10'},
                         'dimensions': {s: dict(c) for s, c in report.pop('_dimensions', {}).items()},
                         'teacher_boxes_by_split': {s: d['counts'].get('teacher_boxes', 0) for s, d in report['splits'].items()},
                         'source_and_classroom_labels': 'not present in the prepared data manifest; filename prefixes are unverified proxies'}
    teacher_boxes = all_boxes
    widths = [b['w'] for b in teacher_boxes]
    heights = [b['h'] for b in teacher_boxes]
    areas = [b['area'] for b in teacher_boxes]
    center_grid = [[0 for _ in range(10)] for _ in range(10)]
    for box in teacher_boxes:
        center_grid[min(9, int(box['y']*10))][min(9, int(box['x']*10))] += 1
    per_image = Counter(record['teacher_boxes'] for record in report['files'])
    report['distribution'].update({'normalized_box_widths': widths, 'normalized_box_heights': heights,
        'normalized_box_areas': areas, 'box_center_heatmap_10x10': center_grid,
        'teacher_boxes_per_image_histogram': dict(per_image),
        'resolution_counts': report['distribution']['dimensions']})
    report['audit_summary'] = {'images': sum(d['counts']['images'] for d in report['splits'].values()),
                               'confirmed_exact_cross_split_pairs': sum(p['kind'] == 'confirmed_exact_cross_split_duplicate' for p in report['duplicate_pairs']),
                               'suspected_perceptual_cross_split_pairs': sum(p['kind'] == 'suspected_perceptual_cross_split' for p in report['duplicate_pairs']),
                               'confirmed_decoded_pixel_cross_split_groups': len(decoded_duplicates),
                               'confirmed_decoded_pixel_duplicate_groups_all_splits': len(decoded_duplicate_groups),
                               'findings': len(report['issues'])}
    preparation_path = root/'preparation.json'
    prep = json.loads(preparation_path.read_text()) if preparation_path.is_file() else {}
    annotation_issues_path = root/'annotation_issues.json'
    prep_actions = Counter(row.get('action', 'unknown') for row in json.loads(annotation_issues_path.read_text())) if annotation_issues_path.is_file() else Counter()
    reconciliation = {}
    for split in ('train', 'val', 'test'):
        measured = report['splits'][split]['counts']
        recorded = prep.get('splits', {}).get(split, {})
        reconciliation[split] = {
            'measured_prepared_images': measured.get('images', 0),
            'reported_prepared_positive_images': recorded.get('positive', 0),
            'image_count_matches_report': measured.get('images', 0) == recorded.get('positive', 0),
            'measured_teacher_annotation_rows': measured.get('raw_annotations', 0),
            'reported_teacher_boxes': recorded.get('teacher_boxes', 0),
            'teacher_row_count_matches_report': measured.get('raw_annotations', 0) == recorded.get('teacher_boxes', 0)
        }
    report['preparation_reconciliation'] = {'splits': reconciliation, 'recorded_source': prep.get('source'),
        'recorded_source_images': {s: prep.get('splits', {}).get(s, {}).get('source_images', 0) for s in ('train', 'val', 'test')},
        'recorded_actions': dict(prep_actions)}
    report['findings'] = [
        {'id': 'M31B-01', 'severity': 'critical', 'affected_splits': ['train', 'val', 'test'],
         'description': 'No independent test split or verified recording/classroom grouping is available in the prepared dataset.',
         'evidence': {'test_images': report['splits']['test']['counts'].get('images', 0),
                      'matched_source_filename_rate': archive_summary['source_name_match_rate'],
                      'prefixed_source_groups_shared_across_train_val': archive_summary.get('processed_prefix_overlap', []),
                      'numeric_only_filenames': archive_summary.get('filename_groups', {})},
         'potential_evaluation_impact': 'The existing validation score cannot establish performance on unseen recordings, rooms, or college classrooms.',
         'recommended_correction': 'Reconstruct and verify recording and room provenance, then reserve group-disjoint validation and untouched test recordings.',
         'additional_training_required': 'Yes, after group-based split reconstruction and training-set review.'},
        {'id': 'M31B-02', 'severity': 'critical', 'affected_splits': ['train', 'val'],
         'description': 'Prepared train and validation splits contain teacher-positive images only; no human-verified teacher-absent images are included.',
         'evidence': {'prepared_positive_images': {s: report['splits'][s]['counts'].get('teacher_images', 0) for s in ('train', 'val')},
                      'human_verified_teacher_negatives': 0,
                      'raw_unverified_no_teacher_candidates': {s: archive_summary.get('splits', {}).get(s, {}).get('unknown_teacher_negative_candidates', 0) for s in ('train', 'val')}},
         'potential_evaluation_impact': 'False-positive behavior on teacher-absent classrooms and student presenters is not measured; absence labels cannot be inferred from missing boxes.',
         'recommended_correction': 'Review raw no-teacher candidates and collect explicit exhaustive negative frames, including student presentations and teacher-absent classrooms.',
         'additional_training_required': 'Yes, if verified negatives are admitted to the training split; use group-disjoint validation and test negatives.'},
        {'id': 'M31B-03', 'severity': 'high', 'affected_splits': ['train', 'val'],
         'description': 'Exact duplicate teacher annotation rows remain in the prepared labels.',
         'evidence': {'duplicate_rows': {s: report['splits'][s]['counts'].get('exact_duplicate_rows', 0) for s in ('train', 'val')},
                      'near_duplicate_box_pairs_iou_ge_0_95_including_exact': {s: report['splits'][s]['counts'].get('near_duplicate_teacher_pairs_iou_0_95', 0) for s in ('train', 'val')},
                      'nonidentical_near_duplicate_box_pairs_iou_ge_0_95': {s: report['splits'][s]['counts'].get('nonidentical_near_duplicate_teacher_pairs_iou_0_95', 0) for s in ('train', 'val')}},
         'potential_evaluation_impact': 'Repeated ground-truth boxes can alter validation matching and metric denominators; this can make the recorded mAP and recall difficult to interpret.',
         'recommended_correction': 'Review duplicate rows against source images; remove only confirmed duplicate annotations, then recompute metrics on corrected labels.',
         'additional_training_required': 'Yes if train labels change; validation-only correction requires reevaluation but not retraining.'},
        {'id': 'M31B-04', 'severity': 'high', 'affected_splits': ['train', 'val'],
         'description': 'Perceptual hashing found cross-split visually similar image candidates; these are not confirmed duplicates or leakage.',
         'evidence': {'dhash_hamming_threshold': 4, 'candidate_pairs': report['audit_summary']['suspected_perceptual_cross_split_pairs'],
                      'confirmed_exact_file_cross_split_pairs': report['audit_summary']['confirmed_exact_cross_split_pairs'],
                      'confirmed_decoded_pixel_cross_split_groups': report['audit_summary']['confirmed_decoded_pixel_cross_split_groups'],
                      'manual_review': report['manual_similarity_review']},
         'potential_evaluation_impact': 'If pairs are adjacent frames or repeated views of the same lecture, validation may be optimistic; repeated room backgrounds can also produce false similarity candidates.',
         'recommended_correction': 'Manually review the private candidate manifest, compare source filenames and adjacent frame numbers, and group confirmed pairs by recording before resplitting.',
         'additional_training_required': 'Only if review confirms leakage and training assignments change.'},
        {'id': 'M31B-05', 'severity': 'medium', 'affected_splits': ['train', 'val'],
         'description': 'The preparation report records clipped teacher boxes, quarantined images, and ignored invalid non-teacher annotations.',
         'evidence': {'preparation_actions': dict(prep_actions),
                      'prepared_invalid_annotations': {s: report['splits'][s]['counts'].get('invalid_annotations', 0) for s in ('train', 'val')},
                      'prepared_corrupt_images': {s: report['splits'][s]['counts'].get('corrupted_images', 0) for s in ('train', 'val')}},
         'potential_evaluation_impact': 'Clipping changes edge-box geometry; quarantined source examples and class-specific label completeness need review.',
         'recommended_correction': 'Review all quarantined examples and a sample of clipped boxes against original images; preserve the existing processed labels until review is complete.',
         'additional_training_required': 'Yes only if confirmed training labels are corrected.'},
        {'id': 'M31B-06', 'severity': 'medium', 'affected_splits': ['train', 'val'],
         'description': 'School-to-college conditions and role attributes are not encoded in the dataset metadata or labels.',
         'evidence': {'available_conditions': [], 'recording_or_room_ids': 'unavailable', 'independent_college_labels': 'none'},
         'potential_evaluation_impact': 'Coverage of adult college teachers, seated or walking teachers, student presenters, teacher-absent rooms, multiple adults, occlusion, distance, camera angle, and lighting is unknown.',
         'recommended_correction': 'Collect authorized college-domain clips and independently annotate teacher boxes, verified absence, room/recording groups, camera conditions, and event ground truth.',
         'additional_training_required': 'Not determined until a group-held-out college evaluation demonstrates a measured gap.'}
    ]
    return report


def write_audit_plots(report, output_dir: Path):
    """Draw compact summary plots with Pillow (already needed by image decoding)."""
    from PIL import Image, ImageDraw
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    def canvas(title):
        image = Image.new('RGB', (1200, 760), 'white')
        draw = ImageDraw.Draw(image)
        draw.text((40, 28), title, fill='#111827')
        return image, draw

    # Split composition: counts are labeled explicitly; unknown negatives are not positives.
    image, draw = canvas('SCB5 raw source and prepared split composition')
    categories = [('source_images', 'Raw source images', '#64748b'), ('images', 'Prepared images', '#2563eb'),
                  ('teacher_images', 'Prepared teacher positive', '#0f766e'),
                  ('raw_unknown', 'Raw no-teacher candidates, unverified', '#d97706'),
                  ('verified', 'Human-verified negatives', '#7c3aed')]
    def split_value(split, key):
        if key == 'source_images':
            return report.get('source_archive', {}).get('splits', {}).get(split, {}).get('images', 0)
        if key == 'raw_unknown':
            return report.get('source_archive', {}).get('splits', {}).get(split, {}).get('unknown_teacher_negative_candidates', 0)
        if key == 'verified':
            return report['splits'][split]['counts'].get('human_verified_teacher_negatives', 0)
        return report['splits'][split]['counts'].get(key, 0)
    max_value = max([split_value(s, k) for s in ('train', 'val', 'test') for k, _, _ in categories] + [1])
    y = 90
    for split in ('train', 'val', 'test'):
        draw.text((40, y), split, fill='#111827')
        y += 24
        for key, label, color in categories:
            value = split_value(split, key)
            bar_width = round(720*value/max_value)
            draw.text((80, y+5), label, fill='#111827')
            draw.rectangle((330, y, 330+bar_width, y+18), fill=color)
            draw.text((338+bar_width, y+4), str(value), fill='#111827')
            y += 30
        y += 20
    image.save(output_dir/'split_composition.png')

    dist = report['distribution']
    image, draw = canvas('Teacher box width and height (normalized xywh)')
    left, top, width, height = 100, 90, 1000, 560
    draw.rectangle((left, top, left+width, top+height), outline='#334155')
    draw.text((left, top+height+12), 'width: 0.0 to 1.0', fill='#111827')
    draw.text((left-72, top), 'height', fill='#111827')
    # Raw values are provided in the distribution arrays; pair by annotation order is not required for the histogram.
    widths = dist.get('normalized_box_widths', [])
    heights = dist.get('normalized_box_heights', [])
    for w, h in zip(widths, heights):
        if 0 <= w <= 1 and 0 <= h <= 1:
            px = left + int(w*width)
            py = top + height - int(h*height)
            draw.ellipse((px-2, py-2, px+2, py+2), fill='#0f766e')
    image.save(output_dir/'box_width_height.png')

    image, draw = canvas('Teacher box center heatmap (10 x 10 normalized image grid)')
    grid = dist.get('box_center_heatmap_10x10', [[0]*10 for _ in range(10)])
    peak = max((value for row in grid for value in row), default=1) or 1
    left, top, cell = 210, 100, 54
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            intensity = round(245 - 180*value/peak)
            color = (intensity, max(0, intensity-20), max(0, intensity-10))
            draw.rectangle((left+x*cell, top+y*cell, left+(x+1)*cell-2, top+(y+1)*cell-2), fill=color, outline='#ffffff')
            if value:
                draw.text((left+x*cell+9, top+y*cell+18), str(value), fill='#111827')
    draw.text((left, top+10*cell+15), 'Box center bins; count is printed in each occupied cell.', fill='#111827')
    image.save(output_dir/'box_center_heatmap.png')

    image, draw = canvas('Prepared image resolutions by split')
    dims = dist.get('dimensions', {})
    totals = Counter()
    for values in dims.values():
        totals.update(values)
    keys = [key for key, _ in totals.most_common(6)]
    other_counts = {split: sum(count for key, count in values.items() if key not in keys) for split, values in dims.items()}
    if any(other_counts.values()):
        keys.append('Other resolutions')
    max_value = max([dims[s].get(key, 0) for s in dims for key in keys] + [1])
    y = 90
    for key in keys:
        draw.text((40, y+8), key, fill='#111827')
        y += 2
        for split, color in (('train', '#0f766e'), ('val', '#2563eb'), ('test', '#7c3aed')):
            value = other_counts.get(split, 0) if key == 'Other resolutions' else dims.get(split, {}).get(key, 0)
            bar = round(700*value/max_value)
            draw.text((250, y+5), split, fill='#111827')
            draw.rectangle((310, y, 310+bar, y+18), fill=color)
            draw.text((318+bar, y+4), str(value), fill='#111827')
            y += 24
        y += 8
    image.save(output_dir/'image_resolutions.png')
    return [str(output_dir/name) for name in ('split_composition.png', 'box_width_height.png', 'box_center_heatmap.png', 'image_resolutions.png')]


def audit(root: Path, recording_groups: dict[str, str] | None = None):
    data=yaml.safe_load((root/'data.yaml').read_text())
    names=data['names']
    names={int(k):str(v) for k,v in (enumerate(names) if isinstance(names,list) else names.items())}
    issues=[];counts={};seen={}
    group_splits: dict[str, str] = {}
    for split in ('train','val','test'):
        images=list((root/'images'/split).rglob('*'))
        images=[p for p in images if p.suffix.lower() in {'.jpg','.jpeg','.png','.webp'}]
        count=Counter();negative=0
        for image in images:
            if recording_groups is not None:
                relative = image.relative_to(root).as_posix()
                group = recording_groups.get(relative)
                if not isinstance(group, str) or not group.strip():
                    issues.append(f'Missing recording group: {relative}')
                elif group_splits.setdefault(group, split) != split:
                    issues.append(f'Recording spans splits: {group} ({relative})')
            digest=hashlib.sha256(image.read_bytes()).hexdigest()
            if digest in seen and seen[digest]!=split:issues.append(f'Exact cross-split duplicate: {image}')
            seen[digest]=split
            label=root/'labels'/split/image.relative_to(root/'images'/split).with_suffix('.txt')
            if not label.is_file():issues.append(f'Missing label file (not assumed negative): {image}');continue
            lines=label.read_text().splitlines();negative+=not any(line.strip() for line in lines)
            for line in lines:
                if not line.strip():continue
                try:
                    cls,x,y,w,h=map(float,line.split())
                    if not cls.is_integer() or int(cls) not in names or not all(math.isfinite(v) for v in (x,y,w,h)) or not (0<w<=1 and 0<h<=1 and 0<=x<=1 and 0<=y<=1 and x-w/2>=-1e-5 and y-h/2>=-1e-5 and x+w/2<=1+1e-5 and y+h/2<=1+1e-5):raise ValueError
                    count[names[int(cls)]]+=1
                except ValueError:issues.append(f'Invalid detection label: {label}: {line}')
        counts[split]={'images':len(images),'explicit_empty_labels':negative,'boxes':dict(count)}
    return {'classes':names,'splits':counts,'issues':issues,'warning':'Exact duplicates only; manually verify source recording/classroom grouping, near duplicates, teacher label coverage, permissions and annotations. This does not certify training readiness.'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--approved',action='store_true');p.add_argument('--groups',type=Path,help='JSON mapping each relative image path to its source recording');p.add_argument('--full',action='store_true',help='Decode images and audit annotations, exact hashes, dimensions and perceptual candidates');p.add_argument('--source-archive',type=Path,help='Optional local source ZIP inspected read-only');p.add_argument('--source-yaml',type=Path,help='Optional original dataset class metadata YAML');p.add_argument('--out',type=Path,help='Write JSON report to this path');p.add_argument('--plots-dir',type=Path,help='Optional directory for Pillow summary plots');a=p.parse_args()
    if not a.approved:p.error('Confirm permitted local use first')
    report=(audit_integrity(a.root, a.source_archive, a.source_yaml) if a.full else audit(a.root, json.loads(a.groups.read_text()) if a.groups else None))
    encoded=json.dumps(report,indent=2,default=lambda x: int(x) if hasattr(x, '__int__') else str(x))
    if a.out:
        a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(encoded+'\n')
    if a.plots_dir:
        plot_paths = write_audit_plots(report, a.plots_dir)
        print('Plots written: ' + ', '.join(plot_paths))
    if a.out:
        print(f"Audit JSON written to {a.out}; images={report.get('audit_summary', {}).get('images', 0)}; findings={report.get('audit_summary', {}).get('findings', 0)}")
    else:
        print(encoded)
    if not a.full:
        raise SystemExit(bool(report['issues']))

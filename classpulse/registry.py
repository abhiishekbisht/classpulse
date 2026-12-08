"""Register immutable local model references after training or roll back selection."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]


def selected_teacher(root):
    from .detectors import ModelSpec

    selected = json.loads((root / "configs/selected-model.json").read_text())
    version = selected["version"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", version):
        raise ValueError("Invalid selected model version.")
    registered = json.loads((root / "configs/models" / (version + ".json")).read_text())
    if registered != selected:
        raise ValueError("Model selection differs from its registry entry.")
    spec = ModelSpec.from_config(registered, root)
    if not spec.checkpoint.is_file() or spec.label != "teacher" or not spec.sha256:
        raise ValueError("Registered teacher checkpoint or checksum is missing.")
    return spec


def select(root: Path, version: str) -> None:
    record = root/'configs'/'models'/f'{version}.json'
    spec = json.loads(record.read_text())
    target = root/'configs'/'selected-model.json'
    with NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as temp:
        json.dump(spec, temp, indent=2)
    os.replace(temp.name, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('--checkpoint', type=Path)
    parser.add_argument('--metrics', type=Path)
    args = parser.parse_args()
    if not args.version.isascii() or not args.version.replace('-', '').replace('_','').isalnum():
        parser.error('Use letters, digits, hyphens and underscores for the version')
    if args.checkpoint:
        path = args.checkpoint.resolve()
        if not path.is_relative_to(ROOT) or not path.is_file() or path.suffix != '.pt':
            parser.error('Supply an existing local project .pt checkpoint')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        spec = dict(identifier='YOLO11-teacher', version=args.version, backend='ultralytics',
                    checkpoint=str(path.relative_to(ROOT)), label='teacher', sha256=digest,
                    class_map_status='validated on first trusted load',
                    metrics=json.loads(args.metrics.read_text()) if args.metrics else None)
        directory = ROOT/'configs'/'models'
        directory.mkdir(exist_ok=True)
        with (directory/f'{args.version}.json').open('x') as output:
            json.dump(spec, output, indent=2)
    select(ROOT, args.version)


if __name__ == '__main__':
    main()

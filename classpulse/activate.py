"""Post-training only. Archive a completed 30-epoch E02 run and register its metrics."""
import argparse
import csv
import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from .registry import ROOT
from .detectors import LocalDetector,ModelSpec


def read_completed(run: Path):
    with (run/'results.csv').open() as stream:
        rows = [{k.strip():v.strip() for k,v in row.items()} for row in csv.DictReader(stream)]
    if not rows or int(rows[-1]['epoch']) != 30:
        raise ValueError("Expected the completed epoch 30 validation row")
    best = run/'weights/best.pt'
    if not best.is_file() or not (run/'args.yaml').is_file():
        raise ValueError("Select the finished run containing args.yaml and weights/best.pt")
    return best,rows[-1]


def main():
    import subprocess
    import sys
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--training-exited',action='store_true',required=True,
                        help='Confirm that the training terminal has finished writing final checkpoints')
    args=parser.parse_args()
    run=args.run.resolve()
    if not run.is_relative_to(ROOT):
        parser.error("Select a completed run in this project")
    best, metrics = read_completed(run)
    archive=ROOT/'private-data/models/E02.pt'
    archive.parent.mkdir(parents=True,exist_ok=True)
    if archive.exists():
        parser.error("E02 archive exists; inspect the existing registration before retrying")
    with NamedTemporaryFile(dir=archive.parent,suffix='.pt',delete=False) as temp:
        staging=Path(temp.name)
    try:
        shutil.copyfile(best,staging)
        spec=ModelSpec('YOLO11n','E02','ultralytics',staging,'teacher')
        LocalDetector(spec,.6,'cpu')._load()
        archive.hardlink_to(staging)
        with NamedTemporaryFile(mode='w',dir=archive.parent) as record:
            json.dump(dict(run=str(run.relative_to(ROOT)),training_args=(run/'args.yaml').read_text(),
                           epoch_30_validation=metrics),record)
            record.flush()
            subprocess.run([sys.executable,'-m','classpulse.registry','E02','--checkpoint',str(archive),
                            '--metrics',record.name],check=True)
    finally:
        staging.unlink(missing_ok=True)


if __name__=='__main__':
    main()

"""Read the experiment catalog and the original Ultralytics records in append order."""
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml


ROOT = Path(__file__).resolve().parents[1]
RUNS = json.loads((ROOT / 'configs/research/experiments.json').read_text())['training_runs']


def artifact(relative):
    path = ROOT / relative
    if not path.exists():
        raise FileNotFoundError(f'Restore the local experiment artifact at {relative}')
    return path


def configuration(experiment):
    return yaml.safe_load(artifact(Path(RUNS[experiment]['run']) / 'args.yaml').read_text())


def history(experiment):
    frame = pd.read_csv(artifact(Path(RUNS[experiment]['run']) / 'results.csv'))
    frame.columns = frame.columns.str.strip()
    frame.index = pd.RangeIndex(1, len(frame) + 1, name='CSV record')
    return frame


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

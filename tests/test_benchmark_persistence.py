"""Recorded pipeline parity and persistent benchmark acceptance checks."""
import csv
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from classpulse.detectors import LocalDetector
from classpulse.monitor import Monitor
from classpulse.recording_video import write_blank_mp4
from classpulse.repositories import StudioRepository
from scripts import run_36video_benchmark as benchmark


@pytest.fixture
def evaluation(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(root / "configs", tmp_path / "configs")
    for name in ("selected-model.json", "person_detector.json"):
        model = json.loads((root / "configs" / name).read_text())
        path = tmp_path / model["checkpoint"]
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / model["checkpoint"], path)

    def predict(detector, _frame):
        detector.actual_device = "cpu"
        return []

    monkeypatch.setattr(LocalDetector, "predict", predict)
    folder = tmp_path / benchmark.COLLECTION / "normalized/held_out"
    folder.mkdir(parents=True)
    write_blank_mp4(folder / "ouc_fixture.mp4")
    results = tmp_path / "benchmark.json"
    return tmp_path, folder, results


def _run(root, results, *, fps="5", profile="hybrid_g3"):
    return benchmark.run(root, benchmark._collect_videos(root), results,
                         fps_preset=fps, profile_id=profile, device="cpu")


def _rows(results):
    return json.loads(results.read_text())["results"]


def test_benchmark_persists_recording_observations_and_matches_studio(evaluation):
    root, _, results = evaluation
    assert _run(root, results) == 0
    row, = _rows(results)
    repo = StudioRepository()
    assert repo.analysis_recording_id(row["session_id"]) == row["recording_id"]
    assert repo.observation_count(row["session_id"]) == row["sampled_frames"] == 8
    assert row["effective_observation_fps"] == 4  # 8 FPS fixture with stride 2.
    folder = root / "private-data/outputs" / row["session_id"]
    with (folder / "observations.csv").open(newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 8
    report = json.loads((folder / "report.json").read_text())
    assert report["recording"]["filename"] == "ouc_fixture.mp4"
    assert report["source_metadata"]["source"] == "OUC-CGE"
    assert report["detection_summary"]["analyzed_frames"] == 8
    assert all(interval["state"] != "no_data" for interval in report["timeline"])

    monitor = Monitor(root)
    studio_id = monitor.start(row["recording_id"], fps_preset="5", device="cpu")
    assert monitor.worker is not None
    monitor.worker.join(timeout=15)
    assert repo.observation_count(studio_id) == 8
    snapshot = repo.analysis_snapshot(studio_id)
    assert snapshot is not None
    assert snapshot["report_ready"]
    assert snapshot["performance"]["configuration"] == row["configuration"]
    assert row["configuration"]["preserve_teacher_candidates"] is True


def test_resume_requires_matching_identity_and_valid_artifacts(evaluation):
    root, _, results = evaluation
    assert _run(root, results) == 0
    old, = _rows(results)
    assert _run(root, results) == 0
    assert _rows(results) == [old]
    folder = root / "private-data/outputs" / old["session_id"]
    (folder / "observations.csv").write_text("seq,source_video_seconds\n")
    assert _run(root, results) == 0
    original, replacement = _rows(results)
    assert original["session_id"] != replacement["session_id"]
    assert original["evaluation_identity"] == replacement["evaluation_identity"]
    assert _run(root, results, fps="10") == 0
    assert _run(root, results, profile="hybrid_g2") == 0
    annotations = root / benchmark.COLLECTION / "annotations/review"
    annotations.mkdir(parents=True)
    (annotations / "ouc_fixture_annotation_template.json").write_text('{"frames":[]}')
    assert _run(root, results) == 0
    rows = _rows(results)
    assert len({row["evaluation_identity"]["key"] for row in rows}) == 4
    assert rows[-1]["evaluation_identity"]["ground_truth_version"]
    selected = root / "configs/selected-model.json"
    model = json.loads(selected.read_text())
    checkpoint = root / model["checkpoint"]
    checkpoint.write_bytes(b"changed model fixture")
    model["sha256"] = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    for config_path in (selected, root / "configs/models" / f"{model['version']}.json"):
        config_path.write_text(json.dumps(model))
    assert _run(root, results) == 0
    updated = _rows(results)[-1]["evaluation_identity"]
    assert updated["models"]["teacher"]["sha256"] == model["sha256"]
    assert updated["key"] != rows[-1]["evaluation_identity"]["key"]


def test_unreadable_input_and_empty_observations_cannot_finish(evaluation, monkeypatch):
    root, folder, results = evaluation
    (folder / "ouc_broken.mp4").write_bytes(b"not a video")
    monkeypatch.setattr(StudioRepository, "append_observations", lambda *_: None)
    assert _run(root, results) == 2
    broken, empty = _rows(results)
    assert broken["status"] == empty["status"] == "failed"
    snapshot = StudioRepository().analysis_snapshot(empty["session_id"])
    assert snapshot is not None
    assert snapshot["lifecycle"] == "FAILED"
    assert not snapshot["report_ready"]
    assert "incompletely persisted" in empty["error"]

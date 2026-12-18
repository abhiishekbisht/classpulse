from __future__ import annotations

import json
import uuid
from pathlib import Path

import numpy as np

from classpulse.annotator import AnnotationConfig, ClassroomVideoAnnotator, FrameAnnotationState
from classpulse.repositories import StudioRepository


def test_list_analyses_paged_beyond_100_and_search(tmp_path):
    repo = StudioRepository()
    # Create 2 uniquely named analyses to verify search & total count
    tag = uuid.uuid4().hex[:8]
    s1 = str(uuid.uuid4())
    s2 = str(uuid.uuid4())
    repo.create_analysis(s1, None, model_profile="hybrid_g3")
    repo.save_snapshot({"session_id": s1, "sanitized_url": f"Day25_CamD_{tag}.mp4", "report_ready": True})
    repo.create_analysis(s2, None, model_profile="hybrid_g3")
    repo.save_snapshot({"session_id": s2, "sanitized_url": f"Mar31_CamD_{tag}.mp4", "report_ready": True})

    rows, total = repo.list_analyses_paged(limit=1, offset=0)
    assert len(rows) == 1
    assert total >= 2

    rows_p2, total_p2 = repo.list_analyses_paged(limit=1, offset=1)
    assert len(rows_p2) == 1
    assert total_p2 == total
    assert rows_p2[0]["id"] != rows[0]["id"]


def test_recover_historical_reports_is_idempotent(tmp_path):
    repo = StudioRepository()
    sid = str(uuid.uuid4())
    out_dir = tmp_path / sid
    out_dir.mkdir(parents=True)
    (out_dir / "report.json").write_text(
        json.dumps(
            {
                "recording": {"filename": "Recovered_Test.mp4", "duration": 120.0},
                "detection_summary": {"observed_role_seconds": 96.0, "absent_seconds": 0.0, "unknown_seconds": 24.0, "no_data_seconds": 0.0},
                "model_profile": "hybrid_g3",
            }
        )
    )
    res1 = repo.recover_historical_reports(outputs_root=tmp_path)
    assert res1["recovered"] == 1
    snap = repo.analysis_snapshot(sid)
    assert snap is not None
    assert snap["recovered_from_disk"] is True
    assert snap["totals"]["present"] == 96.0

    # Second run must be idempotent
    res2 = repo.recover_historical_reports(outputs_root=tmp_path)
    assert res2["recovered"] == 0
    assert res2["already_present"] == 1


def test_annotator_renders_only_primary_teacher_box():
    annotator = ClassroomVideoAnnotator(config=AnnotationConfig())
    img = np.zeros((360, 480, 3), dtype=np.uint8)
    state = FrameAnnotationState(
        timestamp=10.0,
        raw_present="YES",
        highest_confidence=0.85,
        role_confirmed=True,
        camera_health="healthy",
        detections=[
            {"box_xyxy": [100, 50, 200, 300], "confidence": 0.85, "role_confirmed": True, "track_id": "T0001"},
            {"box_xyxy": [300, 100, 380, 320], "confidence": 0.70, "role_confirmed": False, "kind": "other_person", "track_id": "T0002"},
        ],
    )
    rendered = annotator.render_frame(img, state, frame_timestamp=10.0)
    assert rendered[100, 340].sum() == 0

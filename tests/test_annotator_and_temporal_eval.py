"""Tests for localhost annotator video/temporal endpoints and temporal evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ml import annotate_unseen, evaluate_temporal


def test_pending_annotation_categories_leave_unreviewed_frames_unlabeled() -> None:
    counts = annotate_unseen._pending_category_counts(
        [
            {"reviewed": False, "scenario_tags": []},
            {"reviewed": False, "scenario_tags": ["occlusion", "students_only"]},
            {"reviewed": False, "uncertain": True, "scenario_tags": []},
            {"reviewed": True, "scenario_tags": ["seated"]},
        ]
    )
    assert counts == {
        "untagged": 1,
        "uncertain": 1,
        "seated": 0,
        "occlusion": 1,
        "students_only": 1,
        "standing_students": 0,
        "civil_dress_teacher": 0,
        "competing_candidates": 0,
        "teacher_absent": 0,
    }


def test_annotator_triage_tags_preserve_unreviewed_ground_truth_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest_file = tmp_path / "triage_annotation_template.json"
    manifest_file.write_text(
        json.dumps(
            {
                "frames": [
                    {
                        "id": "pending",
                        "width": 100,
                        "height": 80,
                        "reviewed": False,
                        "teacher_boxes": [],
                        "verified_absent": False,
                        "uncertain": False,
                    },
                    {
                        "id": "verified",
                        "width": 100,
                        "height": 80,
                        "reviewed": True,
                        "teacher_boxes": [],
                        "verified_absent": True,
                        "uncertain": False,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(annotate_unseen, "_MANIFEST_PATH", manifest_file)
    client = TestClient(annotate_unseen.app)

    page = client.get("/")
    assert page.status_code == 200
    assert "Save Triage Tags (keep pending)" in page.text
    assert 'value="competing_candidates"' in page.text

    triage = client.post(
        "/api/frame/0",
        json={
            "annotator": "reviewer",
            "status": "unreviewed",
            "scenario_tags": ["occlusion", "competing_candidates"],
            "notes": "Needs identity check",
        },
    )
    assert triage.status_code == 200
    pending = triage.json()["frame"]
    assert pending["reviewed"] is False
    assert pending["teacher_boxes"] == []
    assert pending["verified_absent"] is False
    assert pending["scenario_tags"] == ["occlusion", "competing_candidates"]

    protected = client.post(
        "/api/frame/1",
        json={"annotator": "reviewer", "status": "unreviewed"},
    )
    assert protected.status_code == 409


def test_annotator_video_and_temporal_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video_dir = Path("private-data/recordings/uploads")
    video_dir.mkdir(parents=True, exist_ok=True)
    dummy_vid = video_dir / "_test_annotator_dummy.mp4"
    dummy_vid.write_bytes(b"ftypmp42")
    manifest_file = tmp_path / "sample_annotation_template.json"
    manifest_file.write_text(
        json.dumps(
            {
                "dataset": "sample_vid",
                "duration_s": 100.0,
                "source_video": str(dummy_vid),
                "frames": [],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(annotate_unseen, "_MANIFEST_PATH", manifest_file)
    try:
        client = TestClient(annotate_unseen.app)
        vid_res = client.get("/api/video")
        assert vid_res.status_code == 200

        bad_overlap = client.put(
            "/api/temporal-intervals",
            json={
                "annotator": "tester",
                "reviewed": False,
                "intervals": [
                    {"start_s": 0.0, "end_s": 10.0, "category": "teacher_present"},
                    {"start_s": 5.0, "end_s": 15.0, "category": "teacher_absent"},
                ],
            },
        )
        assert bad_overlap.status_code == 422

        bad_oob = client.put(
            "/api/temporal-intervals",
            json={
                "annotator": "tester",
                "reviewed": False,
                "intervals": [
                    {"start_s": 90.0, "end_s": 120.0, "category": "teacher_present"},
                ],
            },
        )
        assert bad_oob.status_code == 422

        ok_res = client.put(
            "/api/temporal-intervals",
            json={
                "annotator": "tester",
                "reviewed": True,
                "observable_entry_at": 10.0,
                "observable_exit_at": 90.0,
                "intervals": [
                    {"start_s": 0.0, "end_s": 10.0, "category": "teacher_absent"},
                    {"start_s": 10.0, "end_s": 90.0, "category": "teacher_present"},
                    {"start_s": 90.0, "end_s": 100.0, "category": "teacher_absent"},
                ],
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["temporal_ground_truth"]["reviewed"] is True
    finally:
        dummy_vid.unlink(missing_ok=True)


def test_evaluate_temporal_rejects_unreviewed_and_computes_exact_metrics(tmp_path: Path) -> None:
    unreviewed_manifest = {
        "video_filename": "demo.mp4",
        "temporal_ground_truth": {"reviewed": False, "intervals": [{"start_s": 0, "end_s": 10, "category": "teacher_present"}]},
    }
    with pytest.raises(ValueError, match="unreviewed"):
        evaluate_temporal.evaluate_pair(unreviewed_manifest, {"timeline": []})

    ann_dir = tmp_path / "annotations"
    out_dir = tmp_path / "outputs" / "sess-1"
    ann_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    (ann_dir / "unrev_annotation_template.json").write_text(json.dumps(unreviewed_manifest), encoding="utf-8")
    reviewed_manifest = {
        "video_filename": "demo.mp4",
        "temporal_ground_truth": {
            "reviewed": True,
            "observable_entry_at": 10.0,
            "observable_exit_at": 90.0,
            "intervals": [
                {"start_s": 0.0, "end_s": 10.0, "category": "teacher_absent"},
                {"start_s": 10.0, "end_s": 90.0, "category": "teacher_present"},
                {"start_s": 90.0, "end_s": 100.0, "category": "teacher_absent"},
            ],
        },
    }
    (ann_dir / "rev_annotation_template.json").write_text(json.dumps(reviewed_manifest), encoding="utf-8")
    report = {
        "session_id": "sess-1",
        "recording": {"filename": "demo.mp4"},
        "timeline": [
            {"start": 0.0, "end": 5.0, "state": "absent"},
            {"start": 5.0, "end": 10.0, "state": "model_supported_role"},   # 5s false presence
            {"start": 10.0, "end": 70.0, "state": "model_supported_role"},  # 60s confirmed
            {"start": 70.0, "end": 80.0, "state": "inferred"},              # 10s inferred
            {"start": 80.0, "end": 90.0, "state": "uncertain"},             # 10s false absence
            {"start": 90.0, "end": 100.0, "state": "no_data"},              # 10s missing
        ],
    }
    (out_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")

    summary = evaluate_temporal.evaluate_directory(ann_dir, tmp_path / "outputs")
    assert summary["verified_temporal_manifests"] == 1
    assert summary["pending_unreviewed_manifests"] == 1
    row = summary["results"][0]
    assert row["gt_present_s"] == 80.0
    assert row["pred_confirmed_s"] == 65.0
    assert row["pred_inferred_s"] == 10.0
    assert row["pred_total_s"] == 75.0
    assert row["abs_duration_error_s"] == 5.0
    assert row["signed_duration_error_s"] == -5.0
    assert row["false_presence_s"] == 5.0
    assert row["false_absence_s"] == 10.0
    assert row["uncertainty_coverage_s"] == 10.0
    assert row["missing_footage_s"] == 10.0
    assert row["entry_timestamp_error_s"] == -5.0
    assert row["exit_timestamp_error_s"] == -10.0

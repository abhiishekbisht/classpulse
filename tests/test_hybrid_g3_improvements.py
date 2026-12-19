"""Targeted tests for Hybrid G3 switching, seated contrast, classroom adaptation, and pseudo-labeling."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from classpulse.classroom_adaptation import ClassroomContextAdapter
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from ml import pseudo_label


def test_controlled_candidate_switching_from_initial_bystander() -> None:
    cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=3,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        switch_margin=0.12,
        switch_confirmation_observations=3,
        role_continuity_hold_seconds=3.0,
    )
    ti = TeacherIntelligence(config=cfg)

    # Bystander (t_bystander) appears first and acquires role at t=0.4s
    dec = None
    for t in (0.0, 0.2, 0.4):
        dec = ti.update(t, [CandidateEvidence("t_bystander", t, 0.50, teaching_zone=True, role_hint=1.0)])
    assert dec is not None and dec.status == "teacher_selected"
    assert dec.track_id == "t_bystander"

    # Real lecturer (t_lecturer) enters with much stronger multi-signal evidence
    for t in (0.6, 0.8, 1.0):
        dec = ti.update(
            t,
            [
                CandidateEvidence("t_bystander", t, 0.46, teaching_zone=False, role_hint=1.0),
                CandidateEvidence(
                    "t_lecturer",
                    t,
                    0.82,
                    teaching_zone=True,
                    board_area=True,
                    posture_hint=0.8,
                    behavior_hint=0.5,
                    seated_crowd_contrast=0.9,
                    role_hint=1.0,
                ),
            ],
        )
    assert dec is not None and dec.status == "teacher_selected"
    assert dec.track_id == "t_lecturer"
    assert dec.reason == "primary_candidate_switched"


def test_adaptive_v3_holds_continuity_during_brief_dip() -> None:
    cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=2,
        evidence_bin_seconds=0.5,
        confirmation_span_seconds=0.5,
        role_continuity_hold_seconds=3.0,
        release_score=0.22,
    )
    ti = TeacherIntelligence(config=cfg)
    ti.update(0.0, [CandidateEvidence("t1", 0.0, 0.85, teaching_zone=True, role_hint=1.0)])
    dec = ti.update(0.5, [CandidateEvidence("t1", 0.5, 0.85, teaching_zone=True, role_hint=1.0)])
    assert dec.track_id == "t1"

    # Brief E02 miss while another weak candidate is present: should hold t1, not jump straight to uncertain
    dec_hold = ti.update(1.5, [CandidateEvidence("other", 1.5, 0.25, role_hint=1.0)])
    assert dec_hold.status == "teacher_selected"
    assert dec_hold.track_id == "t1"
    assert dec_hold.reason == "role_continuity_hold"

    # After hold window expires, stale track is no longer held indefinitely
    dec_expired = ti.update(5.0, [CandidateEvidence("other", 5.0, 0.25, role_hint=1.0)])
    assert dec_expired.track_id is None


def test_classroom_context_adapter_derives_provisional_priors() -> None:
    adapter = ClassroomContextAdapter(rows=10, cols=10, min_observations=20)
    # Compact seated occupants in bottom-left
    for i in range(15):
        adapter.observe("s1", (100, 600, 200, 710), 1280, 720, is_new_track=(i == 0))
    # Upright moving lecturer at top-center/front
    for i in range(15):
        x = 500 + i * 15
        adapter.observe("t1", (x, 120, x + 70, 320), 1280, 720, is_new_track=(i == 0))
    adapter.record_track_retired("t1", (1230, 120, 1275, 320), 1280, 720)

    priors = adapter.derive_priors()
    assert priors["available"] is True
    assert priors["provisional"] is True
    assert priors["seating_cells"]
    assert priors["instructional_cells"]
    assert priors["exit_edges"]["right"] == 1


def test_pseudo_label_provenance_rejection_and_leakage_guard(tmp_path: Path) -> None:
    sess = tmp_path / "sess"
    sess.mkdir()
    (sess / "report.json").write_text(json.dumps({"session_id": "s1", "recording": {"filename": "ouc_1.mp4"}}), encoding="utf-8")
    csv_lines = [
        "seq,source_video_seconds,elapsed,confidence,candidate_count,role_confirmed,observation_state,sample_state,camera_health,observation,detections",
        '0,0.0,0.0,0.80,1,True,present,sampled,healthy,{},"[{""confidence"":0.80,""box"":[10,10,50,90]}]"',
        '1,0.5,0.5,0.82,1,True,present,sampled,healthy,{},"[{""confidence"":0.82,""box"":[10,10,50,90]}]"',
        '2,1.0,1.0,0.85,1,True,present,sampled,healthy,{},"[{""confidence"":0.85,""box"":[10,10,50,90]}]"',
        # Low-margin competing frame -> must be rejected
        '3,1.5,1.5,0.70,2,True,present,sampled,healthy,{},"[{""confidence"":0.70,""box"":[10,10,50,90]},{""confidence"":0.68,""box"":[100,10,140,90]}]"',
        # Sustained absent streak -> accepted negative
        '4,2.0,2.0,,0,False,absent,sampled,healthy,{},"[]"',
        '5,2.5,2.5,,0,False,absent,sampled,healthy,{},"[]"',
        '6,3.0,3.0,,0,False,absent,sampled,healthy,{},"[]"',
    ]
    (sess / "observations.csv").write_text("\n".join(csv_lines), encoding="utf-8")

    pl = pseudo_label.generate_pseudo_labels_from_session(sess, min_detector_conf=0.55, min_margin=0.12, min_streak=3)
    assert pl["provenance"] == "automated_pseudo_label"
    assert pl["reviewed"] is False
    assert pl["human_verified"] is False
    assert pl["counts"]["accepted_positive"] == 3
    assert pl["counts"]["accepted_negative"] == 3
    assert pl["counts"]["rejected_uncertain"] == 1

    verified_file = tmp_path / "human.json"
    verified_file.write_text(json.dumps({"reviewed": True, "provenance": "human_verified"}), encoding="utf-8")
    with pytest.raises(ValueError, match="human-verified"):
        pseudo_label.write_pseudo_labels(pl, verified_file)

    split = pseudo_label.split_recordings_without_leakage(["ouc_1.mp4", "Day25_CamD_1.mp4", "Mar31_CamD_1_Credits.mp4"])
    assert split["development"] == ["ouc_1.mp4"]
    assert split["evaluation"] == ["Day25_CamD_1.mp4", "Mar31_CamD_1_Credits.mp4"]

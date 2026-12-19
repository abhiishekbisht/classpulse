"""Tests for uncertainty attribution reconciliation and V3 fresh-acquisition safety."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.session import Session
from classpulse.tracking import TrackingConfig
from scripts.uncertainty_attribution import reconcile_unknown_reasons


def _img() -> np.ndarray:
    return np.zeros((360, 640, 3), dtype=np.uint8)


def _cfg() -> RoleIntelligenceConfig:
    return RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        ambiguity_margin=0.10,
        confirmation_observations=3,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        role_continuity_hold_seconds=3.0,
        tracked_continuity_hold_seconds=8.0,
        track_presence_smoothing_seconds=1.5,
        track_presence_short_gap_seconds=0.9,
    )


def _run_seq(tmp_path: Path, n: int, teacher_preds: dict, person_preds: dict, *, duration: float | None = None) -> dict:
    dur = duration if duration is not None else n / 5.0
    frames = [Frame(i, i / 5, _img(), source_pts_seconds=i / 5) for i in range(n)]
    fusion = Fusion(SyntheticDetector(teacher_preds), SyntheticDetector(person_preds), cadence=1, association=0.35)
    sess = Session(
        tmp_path, dur, 0.2, fusion,
        tracking=True,
        tracking_config=TrackingConfig(allow_track_recovery=True, lost_track_retention_seconds=8.0, occlusion_tolerance_seconds=2.0),
        role_intelligence_config=_cfg(),
        role_profile_id="hybrid_g3",
        contextual_role=True,
        persistence=False,
    )
    return sess.run(frames)


def test_reconcile_unknown_reasons_prevents_duplicate_attribution() -> None:
    samples = [
        {"t": 0.0, "state": "present", "reason": "current_teacher_evidence"},
        {"t": 0.2, "state": "unknown", "reason": "physical_correspondence_unverified"},
        {"t": 0.4, "state": "unknown", "reason": "insufficient_teacher_evidence"},
        {"t": 0.6, "state": "present", "reason": "current_teacher_evidence"},
    ]
    # Suppose [0.2, 0.4) was retrospectively reconciled to inferred, leaving only [0.4, 0.6) unknown
    ledger = [
        {"start": 0.0, "end": 0.2, "state": "present"},
        {"start": 0.2, "end": 0.4, "state": "inferred"},
        {"start": 0.4, "end": 0.6, "state": "unknown"},
        {"start": 0.6, "end": 0.8, "state": "present"},
    ]
    by_reason, total_unknown = reconcile_unknown_reasons(samples, ledger, 0.2)
    assert total_unknown == pytest.approx(0.2, abs=1e-6)
    assert sum(by_reason.values()) == pytest.approx(total_unknown, abs=1e-6)
    assert by_reason == {"no_viable_teacher_candidate": 0.2}


def test_student_near_board_or_standing_after_exit_never_acquired(tmp_path: Path) -> None:
    teacher_box = (100.0, 40.0, 150.0, 180.0)
    student_board_box = (240.0, 40.0, 290.0, 185.0)
    student2_box = (400.0, 120.0, 450.0, 260.0)
    t_preds, p_preds = {}, {}
    for i in range(40):
        t = i / 5
        if i < 6:
            t_preds[i] = [Prediction(i, t, teacher_box, "t", "1", "teacher", 0.86, "syn")]
            p_preds[i] = [Prediction(i, t, teacher_box, "p", "1", "person", 0.90, "syn")]
        else:
            # Teacher exited; multiple students standing near board without teacher-role confidence
            t_preds[i] = []
            p_preds[i] = [
                Prediction(i, t, student_board_box, "p", "1", "person", 0.92, "syn"),
                Prediction(i, t, student2_box, "p", "1", "person", 0.89, "syn"),
            ]
    res = _run_seq(tmp_path, 40, t_preds, p_preds)
    # Only the initial 1.2s teacher presence may be credited; never the 6.8s of standing students
    assert res["totals"]["present"] + res["totals"]["inferred"] <= 1.5


def test_occluded_teacher_while_student_walks_through_teaching_area(tmp_path: Path) -> None:
    teacher_box = (100.0, 40.0, 150.0, 180.0)
    t_preds, p_preds = {}, {}
    for i in range(30):
        t = i / 5
        if i < 6:
            t_preds[i] = [Prediction(i, t, teacher_box, "t", "1", "teacher", 0.85, "syn")]
            p_preds[i] = [Prediction(i, t, teacher_box, "p", "1", "person", 0.90, "syn")]
        else:
            # Separate student walks across teaching area with sub-threshold E02 score (0.30 < 0.449)
            sx = 260.0 + (i - 6) * 10.0
            sbox = (sx, 45.0, sx + 45.0, 185.0)
            t_preds[i] = [Prediction(i, t, sbox, "t", "1", "teacher", 0.30, "syn")]
            p_preds[i] = [Prediction(i, t, sbox, "p", "1", "person", 0.88, "syn")]
    res = _run_seq(tmp_path, 30, t_preds, p_preds)
    assert res["totals"]["present"] + res["totals"]["inferred"] <= 1.5


def test_teacher_sits_while_student_presents_and_competing_candidates() -> None:
    ti = TeacherIntelligence(config=_cfg())
    dec = None
    # Two candidates with similar confidence (< 0.10 ambiguity_margin) -> unknown_competing_candidates
    for i in range(5):
        t = i * 0.2
        dec = ti.update(
            t,
            [
                CandidateEvidence("cand_a", t, 0.72, teaching_zone=True, role_hint=1.0),
                CandidateEvidence("cand_b", t, 0.70, teaching_zone=True, role_hint=1.0),
            ],
        )
    assert dec is not None
    assert dec.track_id is None
    assert dec.status == "unknown_competing_candidates"


def test_numeric_id_reuse_incompatible_motion_and_camera_interruption(tmp_path: Path) -> None:
    box_a = (60.0, 40.0, 110.0, 180.0)
    box_far = (520.0, 200.0, 570.0, 340.0)
    # Track 1 established at [0, 1.0s], then camera outage [1.2, 4.2s] (3.0s > interruption_gap_seconds=2.5),
    # then incompatible person at box_far with same backend track_id="1" and weak E02=0.25
    frames = [Frame(i, i / 5, _img(), source_pts_seconds=i / 5) for i in range(6)] + [
        Frame(i, i / 5, _img(), source_pts_seconds=i / 5) for i in range(22, 30)
    ]
    t_preds = {i: [Prediction(i, i / 5, box_a, "t", "1", "teacher", 0.88, "syn", track_id="1")] for i in range(6)}
    p_preds = {i: [Prediction(i, i / 5, box_a, "p", "1", "person", 0.90, "syn", track_id="1")] for i in range(6)}
    for i in range(22, 30):
        t_preds[i] = [Prediction(i, i / 5, box_far, "t", "1", "teacher", 0.25, "syn", track_id="1")]
        p_preds[i] = [Prediction(i, i / 5, box_far, "p", "1", "person", 0.90, "syn", track_id="1")]

    fusion = Fusion(SyntheticDetector(t_preds), SyntheticDetector(p_preds), cadence=1, association=0.35)
    sess = Session(
        tmp_path, 6.0, 0.2, fusion,
        tracking=True,
        tracking_config=TrackingConfig(allow_track_recovery=True, interruption_gap_seconds=2.5),
        role_intelligence_config=_cfg(),
        role_profile_id="hybrid_g3",
        contextual_role=True,
        persistence=False,
    )
    res = sess.run(frames)
    assert res["totals"]["no_data"] >= 3.0
    assert res["totals"]["present"] + res["totals"]["inferred"] <= 1.2


def test_consecutive_lecture_reset_carries_zero_history() -> None:
    ti = TeacherIntelligence(config=_cfg())
    for t in (0.0, 0.2):
        ti.update(t, [CandidateEvidence("lec1", t, 0.88, teaching_zone=True, role_hint=1.0)])
    dec = ti.update(0.4, [CandidateEvidence("lec1", 0.4, 0.88, teaching_zone=True, role_hint=1.0)])
    assert dec.track_id == "lec1"
    ti.reset_role()
    # After reset_role at lecture boundary, weak candidate must NOT inherit prior confirmation
    dec2 = ti.update(0.6, [CandidateEvidence("lec2", 0.6, 0.30, teaching_zone=True, role_hint=1.0)])
    assert dec2.track_id is None

"""Deterministic tests for Temporal Presence Engine V2 stabilization and debouncing."""

from __future__ import annotations

from pathlib import Path
import numpy as np

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import RoleIntelligenceConfig
from classpulse.presence import State
from classpulse.session import Session
from classpulse.tracking import TrackingConfig


def _img():
    return np.zeros((360, 640, 3), dtype=np.uint8)


def test_temporal_debounce_bridges_single_frame_miss_with_students_present(tmp_path: Path) -> None:
    teacher_box = (100.0, 40.0, 150.0, 180.0)
    student_box = (300.0, 220.0, 350.0, 310.0)

    frames = [Frame(i, i / 5, _img(), source_pts_seconds=i / 5) for i in range(10)]
    teacher_preds = {}
    person_preds = {}
    for i in range(10):
        t = frames[i].timestamp
        person_preds[i] = [Prediction(i, t, student_box, "p", "1", "person", 0.90, "syn")]
        if i == 5:
            # 1-frame detector miss on the teacher while student remains tracked
            teacher_preds[i] = []
        else:
            teacher_preds[i] = [Prediction(i, t, teacher_box, "t", "1", "teacher", 0.85 if i % 2 == 0 else 0.35, "syn")]
            person_preds[i].append(Prediction(i, t, teacher_box, "p", "1", "person", 0.88, "syn"))

    role_cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=3,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        retention_confidence_floor=0.22,
        role_continuity_hold_seconds=3.0,
        tracked_continuity_hold_seconds=8.0,
        track_presence_smoothing_seconds=1.5,
        track_presence_short_gap_seconds=0.9,
        track_presence_debounce_seconds=0.6,
    )
    track_cfg = TrackingConfig(
        allow_track_recovery=True,
        lost_track_retention_seconds=8.0,
        occlusion_tolerance_seconds=2.0,
    )
    fusion = Fusion(SyntheticDetector(teacher_preds), SyntheticDetector(person_preds), cadence=1, association=0.35)
    rows = []
    sess = Session(
        tmp_path,
        2.0,
        0.2,
        fusion,
        tracking=True,
        tracking_config=track_cfg,
        role_intelligence_config=role_cfg,
        role_profile_id="hybrid_g3",
        contextual_role=True,
        persistence=False,
        on_frame=lambda _f, row, _d: rows.append(row),
    )
    res = sess.run(frames)
    totals = res["totals"]
    assert totals["present"] + totals["inferred"] >= 1.2
    assert rows[5]["observation_state"] == "inferred"


def test_competing_teacher_candidate_disables_debounce(tmp_path: Path) -> None:
    teacher_box = (100.0, 40.0, 150.0, 180.0)
    rival_box = (400.0, 40.0, 450.0, 180.0)
    frames = [Frame(i, i / 5, _img(), source_pts_seconds=i / 5) for i in range(5)]
    teacher_preds = {
        0: [Prediction(0, frames[0].timestamp, teacher_box, "t", "1", "teacher", 0.85, "syn")],
        1: [Prediction(1, frames[1].timestamp, teacher_box, "t", "1", "teacher", 0.85, "syn")],
        2: [Prediction(2, frames[2].timestamp, teacher_box, "t", "1", "teacher", 0.85, "syn")],
        3: [Prediction(3, frames[3].timestamp, rival_box, "t", "1", "teacher", 0.78, "syn")],
        4: [Prediction(4, frames[4].timestamp, rival_box, "t", "1", "teacher", 0.78, "syn")],
    }
    person_preds = {
        0: [Prediction(0, frames[0].timestamp, teacher_box, "p", "1", "person", 0.90, "syn")],
        1: [Prediction(1, frames[1].timestamp, teacher_box, "p", "1", "person", 0.90, "syn")],
        2: [Prediction(2, frames[2].timestamp, teacher_box, "p", "1", "person", 0.90, "syn")],
        3: [Prediction(3, frames[3].timestamp, rival_box, "p", "1", "person", 0.90, "syn")],
        4: [Prediction(4, frames[4].timestamp, rival_box, "p", "1", "person", 0.90, "syn")],
    }
    role_cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=3,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        track_presence_debounce_seconds=0.6,
        track_presence_short_gap_seconds=0.9,
    )
    track_cfg = TrackingConfig(allow_track_recovery=True, occlusion_tolerance_seconds=2.0)
    fusion = Fusion(SyntheticDetector(teacher_preds), SyntheticDetector(person_preds), cadence=1, association=0.35)
    sess = Session(
        tmp_path, 1.0, 0.2, fusion, tracking=True, tracking_config=track_cfg,
        role_intelligence_config=role_cfg, role_profile_id="hybrid_g3", contextual_role=True, persistence=False,
    )
    res = sess.run(frames)
    assert res["totals"]["unknown"] > 0.0

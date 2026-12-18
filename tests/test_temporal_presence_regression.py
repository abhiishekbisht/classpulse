from __future__ import annotations

import pytest

from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.policy import Lecture, Policy, State
from classpulse.tracking import Detection, TrackManager, TrackingConfig


def _v3_config() -> RoleIntelligenceConfig:
    return RoleIntelligenceConfig(
        mode="adaptive_v3",
        window_seconds=6.0,
        minimum_confidence=0.45,
        ambiguity_margin=0.10,
        continuity_bonus=0.06,
        confirmation_observations=2,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        person_association_bonus=0.0,
        release_contradiction_bins=2,
        freshness_seconds=3.0,
        release_score=0.22,
        history_capacity=256,
        role_continuity_hold_seconds=3.0,
        continuity_decay_per_second=0.06,
        retention_confidence_floor=0.22,
    )


def test_fluctuating_confidence_over_338s_maintains_continuous_presence():
    cfg = _v3_config()
    intel = TeacherIntelligence(config=cfg)
    lecture = Lecture(Policy(duration=338.0, grace=0, attendance_deadline=0, end_grace=0))

    prev_t = 0.0
    prev_state = State.UNKNOWN
    for sec in range(0, 338):
        t = float(sec)
        # Fluctuate between 0.95 and 0.40 after initial 0.95 acquisition
        conf = 0.95 if sec < 2 or sec % 3 != 0 else 0.40
        dec = intel.update(
            t,
            [CandidateEvidence("T0001", t, conf, role_hint=1.0, previously_confirmed=(sec >= 2))],
        )
        cur_state = State.PRESENT if dec.status == "teacher_selected" else State.UNKNOWN
        if t > prev_t:
            lecture.add(prev_t, t, prev_state)
        prev_t = t
        prev_state = cur_state
    lecture.add(prev_t, 338.0, prev_state)
    totals = lecture.snapshot(338.0)["totals"]
    assert totals["present"] == pytest.approx(337.0, abs=1.0)
    assert totals["absent"] == 0.0
    assert sum(totals.values()) == pytest.approx(338.0, abs=1e-6)


def test_300s_present_and_38s_absent_reconciles_to_exact_88_76_percent():
    lecture = Lecture(Policy(duration=338.0, grace=0, attendance_deadline=0, end_grace=0))
    lecture.add(0.0, 300.0, State.PRESENT)
    lecture.add(300.0, 338.0, State.ABSENT)
    totals = lecture.snapshot(338.0)["totals"]
    assert totals["present"] == pytest.approx(300.0)
    assert totals["absent"] == pytest.approx(38.0)
    assert (totals["present"] / 338.0) * 100.0 == pytest.approx(88.757, abs=0.01)
    assert sum(totals.values()) == pytest.approx(338.0)


def test_student_near_teacher_does_not_steal_confirmed_role():
    cfg = _v3_config()
    intel = TeacherIntelligence(config=cfg)
    # Confirm T0001
    intel.update(0.0, [CandidateEvidence("T0001", 0.0, 0.80, role_hint=1.0)])
    d1 = intel.update(0.4, [CandidateEvidence("T0001", 0.4, 0.80, role_hint=1.0)])
    assert d1.status == "teacher_selected"
    assert d1.track_id == "T0001"

    # Student T0002 appears with low/ambiguous confidence while T0001 drops to 0.35
    d2 = intel.update(
        0.8,
        [
            CandidateEvidence("T0001", 0.8, 0.35, role_hint=1.0, previously_confirmed=True),
            CandidateEvidence("T0002", 0.8, 0.38, role_hint=1.0),
        ],
    )
    assert d2.status == "teacher_selected"
    assert d2.track_id == "T0001"


def test_extended_tracking_loss_transitions_to_uncertainty_never_indefinite_presence():
    cfg = _v3_config()
    intel = TeacherIntelligence(config=cfg)
    intel.update(0.0, [CandidateEvidence("T0001", 0.0, 0.80, role_hint=1.0)])
    d1 = intel.update(0.4, [CandidateEvidence("T0001", 0.4, 0.80, role_hint=1.0)])
    assert d1.status == "teacher_selected"

    # Within 3.0s hold window -> still held
    d2 = intel.update(2.0, [])
    assert d2.status == "teacher_selected"

    # After 3.0s hold window -> expires to non-selected uncertainty
    d3 = intel.update(5.0, [])
    assert d3.status != "teacher_selected"


def test_camera_disconnect_records_no_data_not_absence():
    lecture = Lecture(Policy(duration=120.0, grace=0, attendance_deadline=0, end_grace=0))
    lecture.add(0.0, 60.0, State.PRESENT)
    lecture.add(60.0, 120.0, State.NO_DATA)
    totals = lecture.snapshot(120.0)["totals"]
    assert totals["present"] == pytest.approx(60.0)
    assert totals["no_data"] == pytest.approx(60.0)
    assert totals["absent"] == 0.0
    assert sum(totals.values()) == pytest.approx(120.0)


@pytest.mark.parametrize("fps", [2, 5])
def test_sampling_rate_invariance_on_continuous_track(fps: int):
    cfg = _v3_config()
    intel = TeacherIntelligence(config=cfg)
    tm = TrackManager(config=TrackingConfig(allow_track_recovery=True))
    step = 1.0 / fps
    t = 0.0
    present_s = 0.0
    prev_t = 0.0
    prev_sel = False
    while t < 20.0:
        if prev_sel:
            present_s += t - prev_t
        tracks = tm.update([Detection(t, (100, 100, 200, 300), 0.72, backend_track_id="bt-1")], timestamp=t)
        dec = intel.update(t, [CandidateEvidence(tracks[0].track_id, t, 0.72, role_hint=1.0)])
        prev_t = t
        prev_sel = dec.status == "teacher_selected"
        t += step
    if prev_sel:
        present_s += 20.0 - prev_t
    assert present_s == pytest.approx(19.5, abs=0.6)

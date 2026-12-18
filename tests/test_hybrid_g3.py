from __future__ import annotations

from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.tracking import Detection, TrackManager, TrackingConfig, UltralyticsByteTrackAdapter


def test_adaptive_v3_initial_acquisition_requires_sustained_evidence():
    cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=3,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.8,
        role_continuity_hold_seconds=3.0,
        release_score=0.22,
        retention_confidence_floor=0.22,
    )
    intel = TeacherIntelligence(config=cfg)
    evidence = CandidateEvidence("T0001", 0.0, 0.70, role_hint=1.0)
    assert intel.update(0.0, [evidence]).status == "candidate_accumulating"
    evidence = CandidateEvidence("T0001", 0.4, 0.70, role_hint=1.0)
    assert intel.update(0.4, [evidence]).status == "candidate_accumulating"
    evidence = CandidateEvidence("T0001", 0.8, 0.70, role_hint=1.0)
    decision = intel.update(0.8, [evidence])
    assert decision.status == "teacher_selected"
    assert decision.track_id == "T0001"


def test_track_manager_recovers_missed_and_renumbered_track_within_occlusion_window():
    cfg = TrackingConfig(allow_track_recovery=True, occlusion_tolerance_seconds=2.0)
    tm = TrackManager(config=cfg)

    t1 = tm.update([Detection(0.0, (100, 100, 200, 300), 0.72, backend_track_id="bt-1")], timestamp=0.0)
    assert len(t1) == 1
    tid = t1[0].track_id

    # 0.2s later, normal update
    t2 = tm.update([Detection(0.2, (102, 100, 202, 300), 0.70, backend_track_id="bt-1")], timestamp=0.2)
    assert t2[0].track_id == tid

    # 0.4s: brief miss (0 detections)
    t3 = tm.update([], timestamp=0.4)
    assert t3 == []

    # 0.6s: teacher reappears with renumbered ByteTrack ID bt-9 within occlusion_tolerance_seconds
    t4 = tm.update([Detection(0.6, (104, 100, 204, 300), 0.68, backend_track_id="bt-9")], timestamp=0.6)
    assert len(t4) == 1
    assert t4[0].track_id == tid
    assert t4[0].transition == "recovered"
    assert not t4[0].ambiguous


def test_track_manager_does_not_contest_teacher_with_unmatched_person():
    cfg = TrackingConfig(allow_track_recovery=True)
    tm = TrackManager(config=cfg)
    tracks = tm.update(
        [
            Detection(0.0, (100, 100, 200, 300), 0.75, role="teacher_candidate"),
            Detection(0.0, (105, 105, 205, 305), 0.0, role="person"),
        ],
        timestamp=0.0,
    )
    assert len(tracks) == 2
    assert not tracks[0].ambiguous


def test_adaptive_v3_separates_acquisition_from_continuation_and_expires():
    cfg = RoleIntelligenceConfig(
        mode="adaptive_v3",
        minimum_confidence=0.45,
        confirmation_observations=2,
        evidence_bin_seconds=0.2,
        confirmation_span_seconds=0.4,
        role_continuity_hold_seconds=2.0,
        release_score=0.22,
        retention_confidence_floor=0.22,
        release_contradiction_bins=2,
    )
    intel = TeacherIntelligence(config=cfg)

    # First observation alone should accumulate, not confirm
    d0 = intel.update(0.0, [CandidateEvidence("T0001", 0.0, 0.70, role_hint=1.0)])
    assert d0.status == "candidate_accumulating"

    # Second observation at 0.4s confirms role
    d1 = intel.update(0.4, [CandidateEvidence("T0001", 0.4, 0.70, role_hint=1.0)])
    assert d1.status == "teacher_selected"
    assert d1.track_id == "T0001"

    # Continuation at lower confidence (0.28 >= 0.22 floor) retains teacher
    d2 = intel.update(0.8, [CandidateEvidence("T0001", 0.8, 0.28, role_hint=1.0, previously_confirmed=True)])
    assert d2.status == "teacher_selected"
    assert d2.track_id == "T0001"

    # Brief occlusion at 1.5s (0.7s gap <= 2.0s hold) holds
    d3 = intel.update(1.5, [])
    assert d3.status == "teacher_selected"

    # Long absence at 4.0s (> 2.0s hold) expires cleanly (never indefinite presence)
    d4 = intel.update(4.0, [])
    assert d4.status != "teacher_selected"


def test_bytetrack_adapter_scales_buffer_with_fps():
    bt_5 = UltralyticsByteTrackAdapter(track_buffer_seconds=2.0, frame_rate=5.0)
    bt_10 = UltralyticsByteTrackAdapter(track_buffer_seconds=2.0, frame_rate=10.0)
    assert bt_5._tracker.args.track_buffer == 10
    assert bt_10._tracker.args.track_buffer == 20

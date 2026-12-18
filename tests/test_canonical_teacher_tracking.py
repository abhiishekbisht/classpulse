"""Acceptance regressions for physical identity and current teacher evidence."""

from types import SimpleNamespace

import numpy as np
import pytest

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.session import Session
from classpulse.tracking import Detection, TrackManager, TrackingConfig, UltralyticsByteTrackAdapter

TEACHER = (10, 20, 50, 100)
STUDENT = (160, 20, 200, 100)


def test_fresh_distant_candidate_fragments_delay_uncalibrated_foreground_acquisition():
    config = RoleIntelligenceConfig(mode="adaptive_v3", confirmation_span_seconds=.6, evidence_bin_seconds=.2,
                                    freshness_seconds=1.2, perspective_ambiguity=True)
    selector = TeacherIntelligence(config=config)
    for i, t in enumerate((0., .2, .4)):
        evidence = [CandidateEvidence("near", t, .68, box_height_fraction=.32)]
        if i < 2:
            evidence.append(CandidateEvidence(f"far-{i}", t, .62, box_height_fraction=.12))
        selector.update(t, evidence)
    decision = selector.update(.6, [CandidateEvidence("near", .6, .68, box_height_fraction=.32)])
    assert decision.track_id is None
    assert decision.reason == "competing_candidate_at_different_scale"
    acquired = selector.update(1.6, [CandidateEvidence("near", 1.6, .68, box_height_fraction=.32)])
    assert acquired.track_id == "near"

def physical(t, box=TEACHER, score=.89, backend=None, epoch=0):
    return Detection(t, box, 0.0, backend, role="person", role_eligible=False,
                     person_confidence=score, backend_epoch=epoch)


def manager():
    return TrackManager(config=TrackingConfig(allow_track_recovery=True))


def session_rows(tmp_path, samples, *, negative_seconds=30):
    teachers, people, frames = {}, {}, []
    for i, (t, teacher_boxes, person_boxes) in enumerate(samples):
        frames.append(Frame(i, t, SimpleNamespace(shape=(200, 220, 3)), source_pts_seconds=t))
        for target, label, boxes in ((teachers, "teacher", teacher_boxes), (people, "person", person_boxes)):
            target[i] = [Prediction(i, t, box, "fixture", "1", label, score, "synthetic")
                         for box, score in boxes]
    role = RoleIntelligenceConfig(mode="adaptive_v3", minimum_confidence=.45,
                                  confirmation_observations=2, confirmation_span_seconds=.25,
                                  evidence_bin_seconds=.25, role_continuity_hold_seconds=1.0)
    fusion = Fusion(SyntheticDetector(teachers), SyntheticDetector(people), cadence=1,
                    role_confirmation_confidence=.449, preserve_teacher_candidates=True)
    rows = []
    session = Session(tmp_path, samples[-1][0] + .25, .25, fusion,
                      role_confirmation_threshold=.449, role_intelligence_config=role,
                      tracking_config=TrackingConfig(allow_track_recovery=True, occlusion_tolerance_seconds=.75),
                      on_frame=lambda _packet, record, _duration: rows.append(record),
                      negative_evidence_seconds=negative_seconds, negative_evidence_min_samples=3)
    result = session.run(frames)
    return rows, result


def test_stationary_person_has_one_track_and_real_bytetrack_confidence(monkeypatch):
    tracker = manager()
    tracks = [tracker.update([physical(t)], timestamp=t)[0] for t in (0, .25, .5)]
    assert len({track.track_id for track in tracks}) == 1
    observation = tracks[-1].observations[-1]
    assert observation.person_confidence == .89
    assert observation.teacher_confidence is None
    assert not observation.role_eligible
    assert observation.association_score == 1

    adapter = UltralyticsByteTrackAdapter()
    scores = []
    monkeypatch.setattr(adapter._tracker, "update",
                        lambda boxes, **_: scores.extend(boxes.conf) or np.empty((0, 8)))
    adapter.update([physical(0)])
    assert scores == pytest.approx([.89])


def test_backend_id_cannot_bypass_motion_or_camera_epoch():
    tracker = manager()
    a = (0, 0, 30, 80)
    b = (500, 0, 530, 80)
    first, = tracker.update([Detection(0, a, .78, "bt-1")])
    displaced, = tracker.update([Detection(.2, b, .99, "bt-1")])
    assert displaced.track_id != first.track_id
    assert [obs.timestamp for obs in first.observations] == [0]
    assert first.track_id in tracker.tracks
    resumed, = tracker.update([Detection(3, a, .70, "bt-1", backend_epoch=1)])
    assert resumed.track_id not in {first.track_id, displaced.track_id}
    assert len(resumed.observations) == 1


def test_upper_and_full_body_boxes_keep_one_physical_track():
    tracker = manager()
    short = (100, 100, 160, 180)
    tall = (94, 98, 169, 296)
    first, = tracker.update([Detection(0, short, .75)])
    for i, box in enumerate((tall, short, tall), 1):
        current, = tracker.update([Detection(.2 * i, box, .82)])
        assert current.track_id == first.track_id


def test_ambiguous_displacement_does_not_create_a_persistent_duplicate():
    tracker = manager()
    first, = tracker.update([Detection(0, TEACHER, .75)])
    overlapping = (23, 20, 63, 100)
    unresolved, = tracker.update([Detection(.05, overlapping, .80)])
    assert unresolved.ambiguous
    assert set(tracker.tracks) == {first.track_id}
    recovered, = tracker.update([Detection(.10, TEACHER, .80)])
    assert recovered.track_id == first.track_id


def test_semantics_and_higher_scoring_student_do_not_transfer_the_primary(tmp_path):
    rows, _ = session_rows(tmp_path, [
        (0, [(TEACHER, .75)], [(TEACHER, .81), (STUDENT, .99)]),
        (.25, [(TEACHER, .75)], [(TEACHER, .81), (STUDENT, .99)]),
        (.5, [(TEACHER, .51), (STUDENT, .99)], [(TEACHER, .81), (STUDENT, .99)]),
        (.75, [(STUDENT, .99)], [(TEACHER, .81), (STUDENT, .99)]),
        (1.0, [(TEACHER, .677123), (STUDENT, .99)], [(TEACHER, .81), (STUDENT, .99)]),
    ])
    primary = rows[1]["primary_teacher_track_id"]
    assert primary
    assert all(row["primary_teacher_track_id"] == primary for row in rows[1:])
    assert rows[3]["observation_state"] == "inferred"
    assert not rows[3]["role_confirmed"]
    assert rows[3]["primary_teacher_model_confidence"] is None
    assert rows[3]["presence_basis"] == "physical_tracking"
    assert rows[4]["primary_teacher_model_confidence"] == .677123
    assert rows[4]["confidence"] == .99  # raw E02 output retains the actual highest score
    assert len(rows[4]["detections"]) == 2
    assert next(d for d in rows[4]["detections"] if d["track_id"] == primary)["confidence"] == .677123


def test_occlusion_has_no_stale_box_and_can_recover_then_expire(tmp_path):
    rows, snapshot = session_rows(tmp_path, [
        (0, [(TEACHER, .85)], [(TEACHER, .91)]),
        (.25, [(TEACHER, .85)], [(TEACHER, .91)]),
        (.5, [], []),
        (.75, [(TEACHER, .87)], [(TEACHER, .91)]),
        (1, [(STUDENT, .98)], [(STUDENT, .99)]),
        (1.25, [(STUDENT, .98)], [(STUDENT, .99)]),
        (1.5, [(STUDENT, .98)], [(STUDENT, .99)]),
        (1.75, [(STUDENT, .98)], [(STUDENT, .99)]),
    ])
    assert rows[2]["primary_teacher_state"] == "occluded"
    assert not rows[2]["role_confirmed"]
    assert rows[2]["confidence"] is None and rows[2]["detections"] == []
    assert rows[2]["observation_state"] == "unknown"
    assert rows[3]["primary_teacher_state"] == "recovering"
    assert rows[3]["primary_teacher_track_id"] == rows[1]["primary_teacher_track_id"]
    assert all(row["primary_teacher_track_id"] is None for row in rows[4:])
    assert rows[-1]["primary_teacher_state"] == "uncertain"
    assert snapshot["primary_teacher"]["last_direct"] == .75
    assert snapshot["totals"]["present"] == pytest.approx(.5)


def test_crossing_people_do_not_acquire_the_teacher_from_an_ambiguous_box(tmp_path):
    def box(x):
        return (x, 20, x + 40, 100)

    samples = [
        (0, [(box(50), .85)], [(box(50), .94), (box(110), .94)]),
        (.25, [(box(60), .85)], [(box(60), .94), (box(100), .94)]),
        (.5, [(box(70), .85)], [(box(70), .94), (box(90), .94)]),
        (.75, [(box(80), .97)], [(box(80), .94)]),  # merged crossing
        (1.0, [(box(70), .99)], [(box(70), .94), (box(90), .94)]),  # teacher is moving right
        (1.25, [(box(60), .99)], [(box(60), .94), (box(100), .94)]),
    ]
    rows, _ = session_rows(tmp_path, samples)
    teacher_track = rows[1]["primary_teacher_track_id"]
    assert teacher_track
    assert rows[3]["primary_teacher_track_id"] is None
    for i, x in ((4, 90), (5, 100)):
        assert rows[i]["primary_teacher_track_id"] == teacher_track
        assert rows[i]["presence_basis"] == "physical_tracking"
        primary, = (d for d in rows[i]["detections"] if d["track_id"] == teacher_track)
        assert primary["box_xyxy"] == list(box(x))


def test_confirmed_departure_clears_presence_and_camera_gap_drops_history(tmp_path):
    prefix = [(0, [(TEACHER, .9)], [(TEACHER, .9)]),
              (.25, [(TEACHER, .9)], [(TEACHER, .9)])]
    samples = prefix + [(i / 4, [], []) for i in range(2, 43)]
    rows, snapshot = session_rows(tmp_path / "absence", samples, negative_seconds=1)
    assert rows[-1]["observation_state"] == "absent"
    assert rows[-1]["primary_teacher_state"] == "departed"
    assert snapshot["totals"]["present"] == pytest.approx(.25)

    rows, snapshot = session_rows(tmp_path / "gap", prefix + [
        (4, [(STUDENT, .99)], [(STUDENT, .99)]),
        (4.25, [(STUDENT, .99)], [(STUDENT, .99)]),
    ])
    assert rows[2]["primary_teacher_track_id"] is None
    assert rows[3]["primary_teacher_track_id"] != rows[1]["primary_teacher_track_id"]
    assert snapshot["totals"]["no_data"] == pytest.approx(3.5)


def test_expired_neural_support_with_a_current_person_stays_uncertain(tmp_path):
    prefix = [(0, [(TEACHER, .9)], [(TEACHER, .9)]),
              (.25, [(TEACHER, .9)], [(TEACHER, .9)])]
    rows, _ = session_rows(tmp_path, prefix + [(i / 4, [], [(TEACHER, .99)]) for i in range(2, 24)],
                           negative_seconds=1)
    assert rows[-1]["observation_state"] == "unknown"
    assert rows[-1]["primary_person_observed"]
    assert not rows[-1]["role_confirmed"]
    assert not any(row["observation_state"] == "absent" for row in rows)


def test_leaving_the_camera_view_allows_fresh_acquisition_without_claiming_departure(tmp_path):
    def moving(y):
        return (10, y, 50, y + 80)

    rows, result = session_rows(tmp_path, [
        (i / 4, [(moving(y), .85)], [(moving(y), .9)])
        for i, y in enumerate((101, 105, 110, 115, 120))
    ] + [(i / 4, [(STUDENT, .97)], [(STUDENT, .98)]) for i in range(5, 12)])
    original = rows[1]["primary_teacher_track_id"]
    assert original
    assert all(row["primary_teacher_track_id"] is None for row in rows[5:9])
    assert rows[-1]["primary_teacher_track_id"] not in {None, original}
    assert not any(report["type"] == "Early End Report" for report in result["reports"])
    assert not any(row["observation_state"] == "absent" for row in rows)


def test_long_loss_does_not_promote_a_person_who_competed_with_the_primary(tmp_path):
    rows, _ = session_rows(tmp_path, [
        (0, [(TEACHER, .85)], [(TEACHER, .95), (STUDENT, .98)]),
        (.25, [(TEACHER, .85)], [(TEACHER, .95), (STUDENT, .98)]),
    ] + [(i / 4, [(STUDENT, .99)], [(STUDENT, .99)]) for i in range(2, 56)])
    assert rows[1]["primary_teacher_track_id"]
    assert all(row["primary_teacher_track_id"] is None for row in rows[2:])
    assert rows[-1]["primary_teacher_state"] == "uncertain"


def test_primary_must_reacquire_fresh_role_evidence_after_unverified_loss(tmp_path):
    rows, result = session_rows(tmp_path, [
        (0, [(TEACHER, .85)], [(TEACHER, .95)]),
        (.25, [(TEACHER, .85)], [(TEACHER, .95)]),
    ] + [(i / 4, [(STUDENT, .99)], [(STUDENT, .99)]) for i in range(2, 56)])
    original = rows[1]["primary_teacher_track_id"]
    assert original
    assert all(row["primary_teacher_track_id"] is None for row in rows[2:34])
    assert rows[-1]["primary_teacher_track_id"] not in {None, original}
    assert not any(r["type"] == "Early End Report" for r in result["reports"])

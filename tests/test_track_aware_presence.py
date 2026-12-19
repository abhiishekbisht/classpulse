"""Controlled current-track, role confidence and source-clock regressions."""
from pathlib import Path

import numpy as np
import pytest

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import PrimaryTeacherAssociation, TeacherDecision
from classpulse.monitor import Monitor
from classpulse.presence import LivePresenceLedger, State, interval_totals
from classpulse.session import Session
from classpulse.tracking import Detection, TrackManager, TrackingConfig
from tests.test_canonical_presence import sample

BOX = (40., 40., 90., 145.)
THRESHOLD = .449
CONFIG = Monitor.recorded_baseline(Path(__file__).resolve().parents[1], "hybrid_g3")[4]


def detection(t, score, box=BOX, *, backend=11):
    return Detection(t, box, score or 0., backend_track_id=backend,
                     role="person" if score is None else "teacher_candidate",
                     person_confidence=.95, person_box=box, teacher_box=box if score is not None else None)


@pytest.mark.parametrize("period", [.1, .2, .4])
def test_current_lecturer_stays_supported_through_confidence_and_posture_fluctuation(period):
    tracker = TrackManager(config=TrackingConfig(allow_track_recovery=True))
    primary = PrimaryTeacherAssociation()
    track = tracker.update([detection(0., .9)], timestamp=0.)[0]
    primary.acquire(track.track_id, 0.)
    assert primary.evaluate_current(track, 0., CONFIG, direct_threshold=THRESHOLD)[0] == State.PRESENT

    for index in range(1, round(14 / period)):
        t = round(index * period, 8)
        # Alternating posture and motion retain a compatible physical association.
        box = (40. + t, 43. if index % 2 else 40., 90. + t, 145.)
        score = .30 if index % 4 else None
        current = tracker.update([detection(t, score, box)], timestamp=t)[0]
        assert current.track_id == track.track_id
        result, _ = primary.evaluate_current(current, t, CONFIG, direct_threshold=THRESHOLD)
        assert result == State.INFERRED
    current = tracker.update([detection(14., .9, (54., 40., 104., 145.))], timestamp=14.)[0]
    assert primary.evaluate_current(current, 14., CONFIG, direct_threshold=THRESHOLD)[0] == State.PRESENT


def test_track_reuse_and_sustained_contradiction_do_not_inherit_role():
    tracker = TrackManager(config=TrackingConfig(allow_track_recovery=True))
    old = tracker.update([detection(0., .9)], timestamp=0.)[0]
    primary = PrimaryTeacherAssociation()
    primary.acquire(old.track_id, 0.)
    primary.evaluate_current(old, 0., CONFIG, direct_threshold=THRESHOLD)
    elsewhere = (430., 40., 480., 145.)
    replacement = tracker.update([detection(.2, .90, elsewhere)], timestamp=.2)[0]
    assert replacement.track_id != old.track_id
    assert primary.evaluate_current(replacement, .2, CONFIG, direct_threshold=THRESHOLD)[0] == State.UNKNOWN

    for index in range(2, 22):
        t = index / 5
        current = tracker.update([detection(t, .10)], timestamp=t)[0]
        if current.track_id == primary.track_id:
            state, reason = primary.evaluate_current(current, t, CONFIG, direct_threshold=THRESHOLD)
            if primary.track_id is None:
                assert state == State.UNKNOWN
                assert reason == "sustained_contradictory_role_evidence"
                break
    assert primary.track_id is None


def test_role_switch_requires_sustained_current_challenger():
    tracker = TrackManager(config=TrackingConfig(allow_track_recovery=True))
    current, other = tracker.update([detection(0., .9), detection(0., .9, (430., 40., 480., 145.), backend=12)])
    primary = PrimaryTeacherAssociation()
    primary.acquire(current.track_id, 0.)
    primary.role_evidence = .3
    decision = TeacherDecision(1., other.track_id, .8, "teacher_selected", {current.track_id: .4},
                               evidence={other.track_id: {"positive_time_bins": 6}})
    assert not primary.allows_switch(other, decision, 1., CONFIG, direct_threshold=THRESHOLD)
    assert not primary.allows_switch(None, decision, 1.2, CONFIG, direct_threshold=THRESHOLD)
    assert not primary.allows_switch(other, decision, 1.4, CONFIG, direct_threshold=THRESHOLD)
    assert primary.allows_switch(other, decision, 2.7, CONFIG, direct_threshold=THRESHOLD)


def test_recorded_brief_occlusion_and_genuine_departure(tmp_path):
    frames = [Frame(i, i / 5, np.zeros((180, 320, 3), dtype=np.uint8)) for i in range(50)]
    # High confidence establishes a role, then two empty frames followed by
    # a compatible return. A longer final loss has no retrospective support.
    seen = {i for i in range(27) if i not in (15, 16)}
    teacher = {i: [Prediction(i, frames[i].timestamp, BOX, "fixture", "1", "teacher",
                              .86 if i < 12 or i >= 20 else .30, "test")] for i in seen}
    people = {i: [Prediction(i, frames[i].timestamp, BOX, "fixture", "1", "person", .92, "test")] for i in seen}
    rows: list[dict] = []
    session = Session(
        tmp_path, 10., .2, Fusion(SyntheticDetector(teacher), SyntheticDetector(people), cadence=1,
                                  role_confirmation_confidence=THRESHOLD, preserve_teacher_candidates=True),
        tracking_config=TrackingConfig(allow_track_recovery=True), role_intelligence_config=CONFIG,
        role_confirmation_threshold=THRESHOLD, negative_evidence_seconds=2.0, negative_evidence_min_samples=5,
        on_frame=lambda _frame, row, _duration: rows.append(row),
    )
    result = session.run(frames)
    ledger = result["presence_ledger"]
    totals = interval_totals(ledger["intervals"])
    assert totals["inferred"] >= .4
    assert sum(totals[key] for key in ("present", "inferred", "absent", "unknown", "no_data")) == pytest.approx(10.)
    assert rows[15]["observation_state"] == rows[16]["observation_state"] == "unknown"
    assert any(x["basis"] == "short_gap_continuity" and x["start"] == 3. and x["end"] == 3.4
               for x in ledger["revisions"])
    assert rows[20]["observation_state"] == "present"
    assert rows[49]["observation_state"] == "absent"
    assert totals["absent"] == pytest.approx(4.6)


def test_live_gap_and_outage_have_distinct_accounting():
    ledger = LivePresenceLedger()
    ledger.observe(sample(0., "present", score=.85))
    ledger.observe(sample(.2, "unknown"))
    returned = sample(.6, "inferred")
    returned["track_gap_started_at"] = .2
    ledger.observe(returned)
    ledger.observe(sample(.8, "no_data"))
    resumed = sample(1.2, "present", score=.85)
    resumed["track_gap_started_at"] = .8
    ledger.observe(resumed)
    snapshot = ledger.snapshot(1.4)
    totals = interval_totals(snapshot["intervals"])
    assert totals["inferred"] == pytest.approx(.6)
    assert totals["no_data"] == pytest.approx(.4)
    assert snapshot["departures"] == []
    assert len(snapshot["revisions"]) == 1


@pytest.mark.parametrize("gap,compatible", [(3., True), (3., False), (3.2, True), (15., True), (15.2, True)])
def test_experimental_three_second_gap_requires_compatible_return(gap, compatible):
    from dataclasses import replace

    profile = replace(CONFIG, track_presence_short_gap_seconds=3.)
    tracker = TrackManager(config=TrackingConfig(allow_track_recovery=True, occlusion_tolerance_seconds=3.))
    primary = PrimaryTeacherAssociation()
    original = tracker.update([detection(0., .9)], timestamp=0.)[0]
    primary.acquire(original.track_id, 0.)
    primary.evaluate_current(original, 0., profile, direct_threshold=THRESHOLD)
    for index in range(1, round(gap * 5)):
        stamp = index / 5
        tracker.update([], timestamp=stamp)
        primary.miss(stamp, 3., gap_eligible=True)
        assert primary.status in {"occluded", "uncertain"}
    box = BOX if compatible else (430., 40., 480., 145.)
    returned = tracker.update([detection(gap, .9, box)], timestamp=gap)[0]
    state, _ = primary.evaluate_current(returned, gap, profile, direct_threshold=THRESHOLD)
    if gap == 3. and compatible:
        assert state == State.PRESENT and primary.recovered_gap_at == .2
    else:
        assert state == State.UNKNOWN and primary.recovered_gap_at is None


def test_extended_recovery_applies_only_to_the_established_track():
    tracker = TrackManager(config=TrackingConfig(allow_track_recovery=True, occlusion_tolerance_seconds=2.))
    first = tracker.update([detection(0., .9)], timestamp=0.)[0]
    for stamp in (.5, 1., 1.5, 2., 2.5):
        tracker.update([], timestamp=stamp)
    recovered = tracker.update([detection(3., .9)], timestamp=3., occluded_primary=first.track_id)[0]
    assert recovered.track_id == first.track_id
    assert recovered.transition == "recovered"
    after_outage = tracker.update([detection(6., .9)], timestamp=6., occluded_primary=first.track_id)[0]
    assert after_outage.track_id != first.track_id


def test_three_second_recorded_policy_is_opt_in(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.delenv("CLASSPULSE_CCTV_OCCLUSION_3S", raising=False)
    assert Monitor.recorded_baseline(root, "hybrid_g3")[4].track_presence_short_gap_seconds == .9
    monkeypatch.setenv("CLASSPULSE_CCTV_OCCLUSION_3S", "1")
    assert Monitor.recorded_baseline(root, "hybrid_g3")[4].track_presence_short_gap_seconds == 3.

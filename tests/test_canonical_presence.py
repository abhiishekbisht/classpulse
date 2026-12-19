"""Canonical presence contract, evidence clocks and scheduled report acceptance."""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
from uuid import uuid4

import cv2
import numpy as np
import pytest

from classpulse.analysis_report import generate_report
from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.detectors import LocalDetector, Prediction
from classpulse.monitor import Monitor
from classpulse.presence import (LivePresenceLedger, ObservationRow, PrimaryEvidence, SampledPresenceLedger, State, bind_observation,
                                interval_totals, official_seconds)
from classpulse.punctuality import LecturePunctualityEngine, PunctualityStateMachine
from classpulse.recordings import RecordingCatalog
from classpulse.repositories import StudioRepository


def sample(t, state, *, score=None, raw_score=None, track="teacher"):
    row: ObservationRow = dict(seq=round(t * 10), source_video_seconds=t, elapsed=t, camera_health="healthy",
               observation_state=state, confidence=raw_score, role_confirmed=True, detections=[])
    primary: PrimaryEvidence | None = PrimaryEvidence(teacher_confidence=score, person_confidence=.91, tracking_association_score=.87,
                   teacher_box=[20., 40., 80., 120.] if score is not None else None,
                   person_box=[19., 37., 83., 145.])
    if state == "no_data":
        row["camera_health"] = "no_data"
        primary = None
    return bind_observation(row, primary=primary, track_id=track, established=True, period=.2,
                            raw_box=[300., 40., 450., 160.] if raw_score else None)


def test_current_teacher_neural_box_and_tracking_only_support_remain_distinct():
    direct = sample(0., "present", score=.31, raw_score=.98)["observation"]
    inferred = sample(.2, "inferred", raw_score=.99)["observation"]
    assert direct["display"] == dict(box=[20., 40., 80., 120.], teacher_confidence=.31, teacher_present="YES")
    assert direct["raw_neural"]["confidence"] == .98
    assert direct["teacher_confidence"] == .31
    assert inferred["person_confidence"] == .91
    assert inferred["teacher_confidence"] is None and not inferred["direct_neural_observation"]
    assert inferred["display"] == dict(box=[19., 37., 83., 145.], teacher_confidence=None, teacher_present="YES")
    assert sample(.4, "absent", score=.99)["observation"]["display"]["teacher_present"] == "NO"
    assert sample(.6, "unknown", score=.99)["observation"]["display"]["teacher_present"] == "N/A"


@pytest.mark.parametrize("period", [.1, .2, .4])
def test_supported_duration_is_sampling_invariant(period):
    ledger = SampledPresenceLedger(period)
    for i in range(round(4 / period)):
        stamp = round(i * period, 8)
        ledger.observe(stamp, State.PRESENT if stamp < .8 else State.INFERRED if stamp < 2.4 else State.ABSENT)
    totals = interval_totals(ledger.snapshot(4))
    assert official_seconds(totals) == pytest.approx(2.4)
    assert totals["inferred"] == pytest.approx(1.6)
    assert sum(totals[k] for k in ("present", "inferred", "absent", "unknown", "no_data")) == pytest.approx(4)
    assert totals["no_data"] == 0


def test_jitter_duplicates_camera_outage_and_uncertainty_do_not_double_count():
    ledger = SampledPresenceLedger(.2)
    assert ledger.observe(0., State.PRESENT)
    assert ledger.observe(.213, State.PRESENT)
    assert ledger.observe(.412, State.UNKNOWN)
    assert not ledger.observe(.412, State.ABSENT)
    assert not ledger.observe(.3, State.ABSENT)
    assert ledger.observe(1.112, State.INFERRED)
    assert ledger.observe(1.31, State.NO_DATA)
    result = interval_totals(ledger.snapshot(1.6))
    assert result["present"] == pytest.approx(.412)
    assert result["inferred"] == pytest.approx(.198)
    assert result["unknown"] == pytest.approx(.2)
    assert result["absent"] == 0
    assert result["no_data"] == pytest.approx(.79)
    assert sum(result[k] for k in ("present", "inferred", "absent", "unknown", "no_data")) == pytest.approx(1.6)


def test_live_ledger_distinguishes_departure_confirmation_and_return():
    ledger = LivePresenceLedger()
    initial = sample(0, "present", score=.31)
    initial["supported_appearance_at"] = 0
    ledger.observe(initial)
    ledger.observe(sample(.2, "inferred"))
    ledger.observe(sample(.4, "unknown"))
    absence = sample(.8, "absent")
    absence["absence_started_at"] = .4
    ledger.observe(absence)
    ledger.observe(sample(1, "no_data"))
    ledger.observe(sample(2, "present", score=.87))
    result = ledger.snapshot(2.2)
    assert result["departures"] == [dict(at=.4, confirmed_at=.8, return_at=2, return_confirmed_at=2)]
    assert result["revisions"][0]["basis"] == "sustained_healthy_negative_evidence"
    totals = interval_totals(result["intervals"])
    assert official_seconds(totals) == pytest.approx(.6)
    assert totals["absent"] == pytest.approx(.6)
    assert totals["no_data"] == pytest.approx(1.)


def test_exports_use_persisted_intervals_and_preserve_raw_evidence(tmp_path):
    repo = StudioRepository()
    sid = str(uuid4())
    repo.create_analysis(sid, None, source_type="live_feed")
    repo.save_snapshot(dict(session_id=sid, source_mode="live_feed", duration=2., presence_ledger=dict(
        version=1, intervals=[
            dict(start=0., end=.4, state="present"), dict(start=.4, end=.8, state="inferred"),
            dict(start=.8, end=1.2, state="absent"), dict(start=1.2, end=1.6, state="unknown"),
            dict(start=1.6, end=2., state="no_data"),
        ], revisions=[dict(start=.8, end=1.2, state="absent", basis="reviewed_doorway")],
    )))
    timestamps = [0., .4, .8, 1.2, 1.6]
    repo.append_observations(sid, [
        sample(t, "no_data" if t == 1.6 else "present", score=.7, raw_score=.97)
        for t in timestamps
    ])
    generated = generate_report(tmp_path, sid)
    out = tmp_path / "private-data/outputs" / sid
    with (out / "observations.csv").open() as file:
        rows = list(csv.DictReader(file))
    assert [r["observation_state"] for r in rows] == ["present", "inferred", "absent", "unknown", "no_data"]
    assert rows[2]["sample_state"] == "present"
    saved = generated["observations"][2]
    assert saved["observation"]["teacher_confidence"] == .7
    assert saved["observation"]["raw_neural"]["confidence"] == .97
    assert saved["observation"]["display"]["teacher_present"] == "NO"
    assert generated["detection_summary"]["observed_role_seconds"] == pytest.approx(.8)
    assert generated["detection_summary"]["unknown_seconds"] == pytest.approx(.4)
    assert generated["detection_summary"]["no_data_seconds"] == pytest.approx(.4)
    assert sum(generated["presence_totals"][k] for k in ("present", "inferred", "absent", "unknown", "no_data")) == pytest.approx(2.)
    assert (out / "report.pdf").read_bytes().startswith(b"%PDF")


@pytest.fixture
def occurrence():
    cls = ClassroomRepository()
    room = cls.create_classroom(room_code=f"LEDGER-{uuid4().hex[:7]}", department="Test", camera_label="Fixture")
    result = TimetableRepository().create_schedule(
        classroom_id=room["id"], subject="Presence ledger", assigned_faculty="Fixture",
        schedule_kind="dated", schedule_date="2026-12-22",
        start_time="09:00", end_time="09:20", timezone_name="UTC",
    )["occurrence"]
    yield result["id"], datetime.fromisoformat(result["scheduled_start_at"])
    cls.delete_classroom(room["id"])


def test_scheduled_ledger_reconciles_exact_720_and_early_departure_after_return(occurrence):
    oid, start = occurrence
    engine = LecturePunctualityEngine()
    sid = str(uuid4())
    StudioRepository().create_analysis(sid, None, lecture_occurrence_id=oid)
    ledger = dict(intervals=[
        dict(start=0., end=360., state="absent"), dict(start=360., end=720., state="present"),
        dict(start=720., end=840., state="absent"), dict(start=840., end=1200., state="inferred"),
    ], arrival_at=360, arrival_confirmed_at=370,
        departures=[dict(at=720, confirmed_at=735, return_at=840, return_confirmed_at=850)])
    status = engine.sync_presence(oid, sid, ledger, 1200, final=True)
    assert status["present_seconds"] == 720.
    assert status["inferred_seconds"] == 360.
    assert status["absent_seconds"] == 480.
    assert status["criterion_75_status"] == "NO"
    assert status["delay_seconds"] == 360
    assert status["minutes_late"] == 6.
    assert status["minutes_early"] == 0.
    assert status["early_end_status"] == "returned_before_end"
    departure, = (e for e in status["events"] if e["event_type"] == "departure")
    assert datetime.fromisoformat(departure["event_at"]) == start + timedelta(seconds=720)
    assert datetime.fromisoformat(departure["confirmed_at"]) == start + timedelta(seconds=735)
    result = engine.finalize_occurrence(oid, session_id=sid)
    assert datetime.fromisoformat(result["status_summary"]["departures"][0]["return_at"]) == start + timedelta(seconds=840)
    assert result["early_end_status"] == "returned_before_end"


@pytest.mark.parametrize("offset,expected", [(300, "on_time"), (301, "late_start"), (900, "late_start"),
                                             (901, "post_cutoff_needs_review")])
def test_schedule_boundary_uses_confirmed_person_and_does_not_invent_absence(occurrence, offset, expected):
    oid, start = occurrence
    sid = str(uuid4())
    StudioRepository().create_analysis(sid, None, lecture_occurrence_id=oid)
    status = LecturePunctualityEngine().sync_presence(
        oid, sid, dict(intervals=[dict(start=0., end=2., state="inferred")],
                               arrival_at=0, arrival_confirmed_at=1, departures=[]),
        2, offset=offset, final=True,
    )
    assert status["lecture_status"] == expected
    assert status["delay_seconds"] == offset
    assert status["present_seconds"] == 2
    assert status["no_data_seconds"] == 1198
    assert status["criterion_75_status"] == "PENDING / UNCERTAIN"
    assert datetime.fromisoformat(status["first_observed_at"]) == start + timedelta(seconds=offset)


def test_legacy_state_machine_does_not_reclassify_supported_presence_by_confidence():
    start = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
    machine = PunctualityStateMachine(scheduled_start=start, scheduled_end=start + timedelta(minutes=20), room_code="A",
                                      subject="Fixture", faculty_name="Fixture")
    for i in range(12):
        machine.step(start + timedelta(seconds=i), teacher_present=True, confidence=.17,
                     track_id="T1", neural_detected=False)
    assert machine.arrived
    assert machine.present_sec == 12.


def test_negative_offset_clips_prelecture_time_and_exact_75_percent_qualifies(occurrence):
    oid, _ = occurrence
    sid = str(uuid4())
    StudioRepository().create_analysis(sid, None, lecture_occurrence_id=oid)
    engine = LecturePunctualityEngine()
    ledger = dict(intervals=[dict(start=0., end=910., state="inferred"),
                             dict(start=910., end=1210., state="absent")],
                  arrival_at=0., arrival_confirmed_at=1., departures=[])
    result = engine.sync_presence(oid, sid, ledger, 1210, offset=-10, final=True)
    assert result["present_seconds"] == 900.
    assert result["presence_ratio"] == .75
    assert result["criterion_75_status"] == "YES"
    assert result["no_data_seconds"] == 0.
    assert result["delay_seconds"] == 0.
    assert engine.sync_presence(oid, sid, ledger, 20, offset=-10)["present_seconds"] == 900.


def test_early_candidate_cannot_supply_confirmed_teachers_arrival_time():
    start = datetime(2026, 12, 22, 9, tzinfo=timezone.utc)
    machine = PunctualityStateMachine(scheduled_start=start, scheduled_end=start + timedelta(minutes=20),
                                      room_code="A", subject="Fixture", faculty_name="Fixture")
    for i in range(8):
        machine.step(start + timedelta(seconds=i), teacher_present=True, confidence=.98, track_id="incorrect")
    for i in range(8, 19):
        machine.step(start + timedelta(seconds=i), teacher_present=True, confidence=.62, track_id="teacher")
    assert machine.actual_start_ts == start + timedelta(seconds=8)


def test_uploaded_recording_finalizes_scheduled_report_using_one_offset(tmp_path, monkeypatch, occurrence):
    tmp_path = tmp_path.resolve()
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(root / "configs", tmp_path / "configs")
    for name in ("selected-model.json", "person_detector.json"):
        meta = json.loads((root / "configs" / name).read_text())
        weights = tmp_path / meta["checkpoint"]
        weights.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / meta["checkpoint"], weights)

    def predict(detector, frame):
        detector.actual_device = "cpu"
        role = detector.spec.label
        # A small teacher box outside the calibration teaching zone.
        return [Prediction(frame.identifier, frame.timestamp, (94., 25., 124., 86.), "fixture", "1", role, .94, "test")]

    monkeypatch.setattr(LocalDetector, "predict", predict)
    (tmp_path / "configs/calibration.json").write_text(json.dumps(
        {"teaching_zone": [[0., 0.], [.4, 0.], [.4, .9], [0., .9]]}
    ))
    catalog = RecordingCatalog(tmp_path)
    catalog.uploads.mkdir(parents=True)
    path = catalog.uploads / "fixture.mp4"
    writer = cv2.VideoWriter(str(path), cv2.CAP_FFMPEG, cv2.VideoWriter.fourcc(*"avc1"), 8, (160, 96))
    assert writer.isOpened()
    try:
        pixels = np.random.default_rng(int.from_bytes(uuid4().bytes)).integers(0, 256, (96, 160, 3), dtype=np.uint8)
        for _ in range(16):
            writer.write(pixels)
    finally:
        writer.release()
    recording, _ = catalog.add(path, "uploaded", hashlib.sha256(path.read_bytes()).hexdigest(),
                               local_test_permitted=True)
    assert recording is not None
    validated = catalog.validate(recording["id"])
    assert validated is not None and validated["can_analyze"]
    monitor = Monitor(tmp_path)
    oid, start = occurrence
    sid = monitor.start(recording["id"], device="cpu", fps_preset="5", lecture_occurrence_id=oid,
                        recording_offset_seconds=360)
    assert monitor.worker is not None
    monitor.worker.join(timeout=15)
    repo = StudioRepository()
    snapshot = repo.analysis_snapshot(sid)
    assert snapshot is not None and snapshot["report_ready"]
    assert snapshot["presence_ledger"]["intervals"][0]["start"] == 0.
    assert repo.observations(sid)[0]["source_video_seconds"] == 0.
    report = json.loads((tmp_path / "private-data/outputs" / sid / "report.json").read_text())
    status = report["lecture_punctuality"]
    assert report["recording"]["filename"] == "fixture.mp4"
    assert status["status_summary"]["finalized"]
    assert status["delay_seconds"] == 360.
    assert datetime.fromisoformat(status["first_observed_at"]) == start + timedelta(seconds=360)
    assert status["present_seconds"] > 0
    assert status["status_summary"]["intervals"][-1]["end"] == 1200.


def test_mandatory_43_minute_presence_and_grace_separation():
    """09:00-09:55 (3300s): enters 09:04, leaves 09:22, returns 09:27, leaves 09:52."""
    from classpulse.policy import Policy
    from classpulse.presence import LivePresenceLedger, interval_totals, official_seconds

    ledger = LivePresenceLedger(period=1.0)
    # 09:00 -> 09:04 (0..240s): confirmed absent (late arrival = 240s)
    for t in range(0, 240):
        ledger.observe({"elapsed": float(t), "observation_state": "absent"})
    # 09:04 -> 09:22 (240..1320s): 1080s present
    for t in range(240, 1320):
        ledger.observe({"elapsed": float(t), "observation_state": "present", "supported_appearance_at": 240.0})
    # 09:22 -> 09:27 (1320..1620s): 300s temporary absence
    for t in range(1320, 1620):
        ledger.observe({"elapsed": float(t), "observation_state": "absent", "absence_started_at": 1320.0})
    # 09:27 -> 09:52 (1620..3120s): 1500s present
    for t in range(1620, 3120):
        ledger.observe({"elapsed": float(t), "observation_state": "present"})
    # 09:52 -> 09:55 (3120..3300s): 180s early departure
    for t in range(3120, 3300):
        ledger.observe({"elapsed": float(t), "observation_state": "absent", "absence_started_at": 3120.0})

    snap = ledger.snapshot(3300.0)
    totals = interval_totals(snap["intervals"])
    pres = official_seconds(totals)
    assert pres == pytest.approx(2580.0, abs=1e-6)
    assert totals["absent"] == pytest.approx(720.0, abs=1e-6)
    assert totals["unknown"] == pytest.approx(0.0, abs=1e-6)
    assert totals["no_data"] == pytest.approx(0.0, abs=1e-6)
    assert pres + totals["absent"] + totals["unknown"] + totals["no_data"] == pytest.approx(3300.0, abs=1e-6)
    assert (pres / 3300.0) * 100.0 == pytest.approx(78.181818, abs=1e-4)
    assert snap["arrival_at"] == pytest.approx(240.0, abs=1e-6)
    assert len(snap["departures"]) == 2
    assert snap["departures"][0]["at"] == pytest.approx(1320.0, abs=1e-6)
    assert snap["departures"][0]["return_at"] == pytest.approx(1620.0, abs=1e-6)
    assert snap["departures"][1]["at"] == pytest.approx(3120.0, abs=1e-6)
    assert snap["departures"][1]["return_at"] is None
    # Policy grace (300s) classifies 240s arrival as on time and 180s early departure as on time,
    # without inflating presence duration (stays 2580.0s, not 3300.0s).
    policy = Policy(duration=3300.0, grace=300, attendance_deadline=900, end_grace=300, minimum_ratio=0.75)
    assert snap["arrival_at"] is not None and snap["arrival_at"] <= policy.grace
    assert (3300.0 - snap["departures"][1]["at"]) <= policy.end_grace
    assert pres / policy.duration >= policy.minimum_ratio


def test_left_and_right_censored_presence_semantics():
    """Recording starting/ending with teacher present must reconcile exact duration without inventing entry/exit."""
    from classpulse.policy import Policy
    from classpulse.presence import LivePresenceLedger, interval_totals, official_seconds

    ledger = LivePresenceLedger(period=1.0)
    for t in range(0, 120):
        ledger.observe({"elapsed": float(t), "observation_state": "present", "supported_appearance_at": 0.0})
    snap = ledger.snapshot(120.0)
    totals = interval_totals(snap["intervals"])
    assert official_seconds(totals) == pytest.approx(120.0, abs=1e-6)
    assert snap["arrival_at"] == 0.0
    assert snap["departures"] == []

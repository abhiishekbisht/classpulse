"""Production entry-point checks for scheduled reports and camera isolation."""
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import pytest
from pypdf import PdfReader

from classpulse.canonical_reports import evaluate_class_start, evaluate_early_end
from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.exception_reports import ExceptionReportRepository
from classpulse.live_feed import LiveFeedManager, validate_stream_url
from classpulse.punctuality import LecturePunctualityEngine, ScheduledLectureMonitor
from classpulse.repositories import StudioRepository
from classpulse.webcam import WebcamInferenceManager
from tests.test_live_feed_phase34 import _FakeCapture, _FakePersonDetector, _FakeTeacherDetector
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client


@pytest.fixture
def classroom():
    repo = ClassroomRepository()
    codes = []

    def create(url=None):
        row = repo.create_classroom(room_code=f"READINESS-{uuid4().hex[:9]}",
                                    department="Test", camera_stream_url=url)
        codes.append(row["id"])
        return row["id"]

    yield create
    for room in codes:
        repo.delete_classroom(room)


def occurrence(classroom_id, start, end):
    return TimetableRepository().create_schedule(
        classroom_id=classroom_id, subject="Fixture", assigned_faculty="Timetable role",
        schedule_kind="dated", schedule_date="2026-11-04", start_time=start,
        end_time=end, timezone_name="Asia/Kolkata",
    )["occurrence"]


def test_departure_returns_before_end_and_updates_same_persisted_report(classroom):
    room = classroom()
    row = occurrence(room, "09:00", "09:55")
    oid, sid = row["id"], str(uuid4())
    StudioRepository().create_analysis(sid, None, classroom_id=room, lecture_occurrence_id=oid)
    engine = LecturePunctualityEngine()
    ledger = {"intervals": [{"start": 0., "end": 2460., "state": "present"},
                            {"start": 2460., "end": 2700., "state": "absent"}],
              "arrival_at": 0., "arrival_confirmed_at": 10.,
              "departures": [{"at": 2460., "confirmed_at": 2580.}]}

    def early():
        reports = ExceptionReportRepository().list_reports(violation_code="early_departure")
        return next(item for item in reports if item["lecture_occurrence_id"] == oid)

    provisional = engine.sync_presence(oid, sid, ledger, 2700)
    assert provisional["early_end_status"] == "provisional_early_departure"
    assert not any(event["event_type"] == "early_end" for event in provisional["events"])
    report = early()
    assert report["payload"]["lifecycle"] == "PROVISIONAL"
    assert report["payload"]["canonical_evaluation"]["final_early_departure_s"] == 0.

    ledger["intervals"][-1]["end"] = 2880.
    ledger["intervals"].append({"start": 2880., "end": 3300., "state": "present"})
    ledger["departures"][0]["return_at"] = 2880.
    final = LecturePunctualityEngine().sync_presence(oid, sid, ledger, 3300, final=True)
    assert final["present_seconds"] == 2880. and final["absent_seconds"] == 420.
    assert final["minutes_early"] == 0. and final["final_departure_at"] is None
    assert not any(event["event_type"] == "early_end" for event in final["events"])
    updated = early()
    assert updated["id"] == report["id"]
    payload = updated["payload"]["canonical_evaluation"]
    assert payload["status"] == "RETURNED_BEFORE_END" and payload["temporary_absence_seconds"] == 420.
    assert updated["payload"]["policy_snapshot"] == report["payload"]["policy_snapshot"]
    engine.sync_presence(oid, sid, ledger, 3300, final=True)
    assert early() == updated


def test_missing_window_and_uncertain_tail_cannot_be_final_absence():
    start = datetime(2026, 11, 4, 9, tzinfo=timezone.utc)
    end = start + timedelta(seconds=3300)
    missed = evaluate_class_start(report_id="fixture", scheduled_start=start, scheduled_end=end, generated_at=end,
                                  timeline=[{"start": 400., "end": 900., "state": "absent"}])
    assert missed["status"] == "INSUFFICIENT_FOOTAGE"
    assert missed["window_durations"]["no_data"] == 400.
    result = evaluate_early_end(report_id="fixture", scheduled_start=start, scheduled_end=end, generated_at=end, timeline=[
        {"start": 0., "end": 2400., "state": "present"},
        {"start": 2400., "end": 2900., "state": "absent"},
        {"start": 2900., "end": 3300., "state": "unknown"},
    ])
    assert result["status"] == "UNCERTAIN"
    assert result["lifecycle"] == "PROVISIONAL"
    assert result["final_early_departure_s"] == 0.


def test_late_arrival_and_temporary_absence_reconcile_in_all_exports(classroom, tmp_path):
    from classpulse.server import app

    room = classroom()
    oid, sid = occurrence(room, "09:00", "09:55")["id"], str(uuid4())
    StudioRepository().create_analysis(sid, None, classroom_id=room, lecture_occurrence_id=oid)
    intervals = [
        {"start": 0., "end": 420., "state": "absent"},
        {"start": 420., "end": 2460., "state": "present"},
        {"start": 2460., "end": 2880., "state": "absent"},
        {"start": 2880., "end": 3300., "state": "present"},
    ]
    ledger = {"intervals": intervals, "arrival_at": 420., "arrival_confirmed_at": 430.,
              "departures": [{"at": 2460., "confirmed_at": 2580., "return_at": 2880.}]}
    result = LecturePunctualityEngine().sync_presence(oid, sid, ledger, 3300, final=True)
    assert result["present_seconds"] == 2460. and result["absent_seconds"] == 840.
    assert result["final_departure_at"] is None
    rows = {row["report_type"]: row for row in ExceptionReportRepository().list_reports()
            if row["lecture_occurrence_id"] == oid}
    client = make_authenticated_client(app)
    try:
        totals = {"scheduled_duration_seconds": 3300., "presence_seconds": 2460., "absence_seconds": 840.}
        for route, title, metrics, labels in (
            ("class-start", "Class Start Report",
             {"arrival_delay_seconds": 420., "delay_beyond_grace_seconds": 120.},
             {"Arrival delay": 420., "Delay beyond grace": 120.}),
            ("early-end", "Early End Report",
             {"temporary_absence_seconds": 420., "final_early_departure_seconds": 0.},
             {"Temporary absence": 420., "Final early departure": 0.}),
        ):
            url = f"/api/reports/{route}/{rows[title]['id']}"
            detail = client.get(url)
            assert detail.status_code == 200
            report = detail.json()
            assert report["canonical_timeline"] == intervals
            assert report["timezone"] == "Asia/Kolkata"
            assert report["identity_verification_status"] == "UNVERIFIED_ROLE_INFERENCE_ONLY"
            assert client.get(f"{url}/export?format=json").json() == report
            csv_response = client.get(f"{url}/export?format=csv")
            assert csv_response.status_code == 200
            record = next(csv.DictReader(io.StringIO(csv_response.text)))
            assert json.loads(record["canonical_timeline"]) == intervals
            assert json.loads(record["policy_snapshot"]) == report["policy_snapshot"]
            assert record["timezone"] == report["timezone"]
            for key, value in (totals | metrics).items():
                assert report[key] == float(record[key]) == value
            assert record["departure_at" if route == "class-start" else "actual_start"] == ""
            pdf = client.get(f"{url}/export?format=pdf")
            assert pdf.status_code == 200
            pdf_path = tmp_path / f"scenario-c-{route}.pdf"
            pdf_path.write_bytes(pdf.content)
            pdf_text = " ".join(" ".join(page.extract_text() for page in PdfReader(pdf_path).pages).split())
            for label, value in ({"Presence": 2460., "Confirmed absence": 840.} | labels).items():
                assert f"{label} (seconds): {value}" in pdf_text
    finally:
        clear_auth_overrides(app)


def test_scheduler_skips_camera_less_room_and_transitions_in_same_tick(classroom):
    no_camera = classroom()
    camera = classroom("rtsp://127.0.0.1:8554/classroom")
    occurrence(no_camera, "08:55", "09:55")
    first = occurrence(camera, "09:00", "09:55")
    second = occurrence(camera, "09:55", "10:50")

    class Live:
        active = False

        def start(self, sid, *, lecture_occurrence_id, **kwargs):
            StudioRepository().create_analysis(sid, None, classroom_id=camera,
                                               lecture_occurrence_id=lecture_occurrence_id, source_type="live_feed")
            self.active = True

        def stop(self, sid, **kwargs):
            self.active = False

        def disconnect(self):
            self.active = False

    class Idle:
        active = False
        worker = None

    feed = Live()
    clock = [datetime.fromisoformat(first["scheduled_start_at"]) + timedelta(seconds=15)]
    monitor = ScheduledLectureMonitor(live_feed=feed, webcam=Idle(), monitor=Idle(), now_fn=lambda: clock[0])
    monitor.tick()
    assert monitor.active_occurrence_id == first["id"]
    first_job = monitor.active_session_id
    monitor.tick()
    assert monitor.active_session_id == first_job
    clock[0] = datetime.fromisoformat(first["scheduled_end_at"])
    monitor.tick()
    assert monitor.active_occurrence_id == second["id"]
    assert monitor.active_session_id != first_job


def test_production_camera_networks_reject_external_or_unlisted_hosts(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_ENV", "production")
    monkeypatch.setenv("CLASSPULSE_CAMERA_NETWORKS", "10.40.8.0/24")
    assert validate_stream_url("rtsp://10.40.8.12:554/class") == "rtsp://10.40.8.12:554/class"
    with pytest.raises(ValueError, match="outside"):
        validate_stream_url("rtsp://169.254.169.254/class")
    with pytest.raises(ValueError, match="numeric"):
        validate_stream_url("rtsp://camera.example/class")
    with pytest.raises(ValueError, match="RTSP"):
        validate_stream_url("http://10.40.8.12")


def test_recurring_occurrence_materializes_once_on_institutional_weekday(classroom):
    room = classroom()
    repo = TimetableRepository()
    schedule = repo.create_schedule(classroom_id=room, subject="Recurring", assigned_faculty="Fixture",
                                    schedule_kind="recurring", day_of_week=2, start_time="09:00", end_time="09:55")
    # 03:35 UTC is 09:05 in the schedule's Asia/Kolkata timezone.
    now = datetime(2026, 11, 4, 3, 35, tzinfo=timezone.utc)
    repo.materialize_due_recurring(now)
    repo.materialize_due_recurring(now + timedelta(minutes=1))
    rows = [row for row in repo.list_occurrences() if row["schedule_id"] == schedule["id"]]
    assert len(rows) == 1
    assert rows[0]["occurrence_date"] == "2026-11-04"
    assert datetime.fromisoformat(rows[0]["scheduled_start_at"]) == now - timedelta(minutes=5)


def test_schedule_override_preserves_cancelled_occurrence_and_audits_substitute(classroom):
    repo = TimetableRepository()
    room = classroom()
    clock = datetime.now(timezone.utc).date() + timedelta(days=2)
    items = []
    for start, end in (("09:00", "09:55"), ("09:55", "10:50")):
        items.append(repo.create_schedule(
            classroom_id=room, subject="Fixture", assigned_faculty="Assigned", schedule_kind="dated",
            schedule_date=clock.isoformat(), start_time=start, end_time=end,
        )["occurrence"])
    updated = repo.reschedule_assignment(items[0]["id"], cancelled=False, substitute="Covering",
                                         reason="Substitution", actor="pytest")
    assert updated["assigned_faculty"] == "Covering"
    cancelled = repo.reschedule_assignment(items[1]["id"], cancelled=True, substitute=None,
                                           reason="Holiday", actor="pytest")
    assert cancelled["status"] == "cancelled" and cancelled["id"] == items[1]["id"]
    stored = repo.create_occurrence_from_schedule(cancelled["schedule_id"], clock.isoformat())
    assert stored["status"] == "cancelled" and stored["id"] == cancelled["id"]


def test_recurring_revisions_and_holidays_use_the_local_occurrence_date(classroom, monkeypatch):
    room = classroom()
    repo = TimetableRepository()
    def create(faculty: str, effective_from: str | None = None):
        return repo.create_schedule(
            classroom_id=room, subject="Fixture", schedule_kind="recurring", day_of_week=2,
            start_time="09:00", end_time="09:55", timezone_name="Asia/Kolkata",
            assigned_faculty=faculty, effective_from=effective_from,
        )

    initial = create("Initial")
    revision = create("Revision", "2026-11-11")
    assert revision["effective_from"] == "2026-11-11"
    monkeypatch.setenv("CLASSPULSE_CLOSED_DATES", "2026-11-18")
    for dt in (4, 11, 18, 25):
        repo.materialize_due_recurring(datetime(2026, 11, dt, 3, 35, tzinfo=timezone.utc))
    actual = {item["occurrence_date"]: item["schedule_id"] for item in repo.list_occurrences(room)}
    assert actual == {"2026-11-04": initial["id"], "2026-11-11": revision["id"], "2026-11-25": revision["id"]}


def test_scheduled_restart_resumes_same_job_and_marks_gap_no_data(classroom, tmp_path):
    url = "rtsp://127.0.0.1:8554/classroom"
    row = occurrence(classroom(url), "09:00", "09:55")
    configs = tmp_path / "configs"
    configs.mkdir()
    project = Path(__file__).resolve().parents[1]
    shutil.copy(project / "configs/role_intelligence_profiles.json", configs)
    sid, oid = uuid4().hex, row["id"]
    start = datetime.fromisoformat(row["scheduled_start_at"])
    repo = StudioRepository()

    def manager():
        engine = WebcamInferenceManager(tmp_path)
        engine._teacher_detector = _FakeTeacherDetector()
        engine._person_detector = _FakePersonDetector()
        return LiveFeedManager(tmp_path, engine)

    saved = Event()
    save_snapshot = StudioRepository.save_snapshot

    def notify_saved(self, snapshot):
        save_snapshot(self, snapshot)
        if snapshot.get("observation_count"):
            saved.set()

    first, second = manager(), manager()
    with (
        patch("classpulse.live_feed._open_capture", side_effect=lambda _url: _FakeCapture()),
        patch.object(StudioRepository, "save_snapshot", notify_saved),
    ):
        first.start(sid, stream_url=url, lecture_occurrence_id=oid, scheduled_at=start)
        try:
            assert saved.wait(5.)
        finally:
            first.stop(sid, suspend=True)
            first.disconnect()
        old_count = repo.observation_count(sid)
        saved.clear()
        second.start(sid, stream_url=url, lecture_occurrence_id=oid, scheduled_at=start + timedelta(seconds=20))
        try:
            assert saved.wait(5.)
        finally:
            finished = second.stop(sid, finalized_at=datetime.fromisoformat(row["scheduled_end_at"]))
            second.disconnect()
    assert finished is not None and finished["report_ready"] is True
    assert repo.observation_count(sid) > old_count
    assert any(span["state"] == "no_data" and span["end"] - span["start"] >= 15.
               for span in finished["presence_ledger"]["intervals"])

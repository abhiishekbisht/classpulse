"""Regression tests for canonical Class Start & Early End reports and secure exports."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi.testclient import TestClient

from classpulse.canonical_reports import evaluate_class_start, evaluate_early_end
from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.exception_reports import ExceptionReportRepository
from classpulse.server import app
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 18, hour, minute, 0, tzinfo=timezone.utc)


def test_class_start_all_mandatory_scenarios() -> None:
    s0, e0 = _dt(9, 0), _dt(9, 55)
    gen_after_win = _dt(9, 16)

    # 1. Arrival at scheduled start
    r1 = evaluate_class_start(report_id="c1", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 900.0, "state": "present"}])
    assert r1["status"] == "ON_TIME"
    assert r1["actual_arrival_delay_s"] == 0.0

    # 2. Arrival within grace (180s)
    r2 = evaluate_class_start(report_id="c2", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 180.0, "state": "absent"}, {"start": 180.0, "end": 900.0, "state": "present"}])
    assert r2["status"] == "ON_TIME"
    assert r2["delay_beyond_grace_s"] == 0.0

    # 3. Arrival exactly at grace boundary (300s)
    r3 = evaluate_class_start(report_id="c3", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 300.0, "state": "absent"}, {"start": 300.0, "end": 900.0, "state": "present"}])
    assert r3["status"] == "ON_TIME"

    # 4. Arrival after grace (420s)
    r4 = evaluate_class_start(report_id="c4", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 420.0, "state": "absent"}, {"start": 420.0, "end": 900.0, "state": "present"}])
    assert r4["status"] == "LATE_START"
    assert r4["delay_beyond_grace_s"] == 120.0

    # 5. Arrival exactly at monitoring-window boundary (900s)
    r5 = evaluate_class_start(report_id="c5", scheduled_start=s0, scheduled_end=e0, generated_at=_dt(9, 20),
                              timeline=[{"start": 0.0, "end": 900.0, "state": "absent"}, {"start": 900.0, "end": 1200.0, "state": "present"}])
    assert r5["status"] == "LATE_START"

    # 6. Arrival after monitoring window (1200s) supersedes prior non-attendance
    r6 = evaluate_class_start(report_id="c6", scheduled_start=s0, scheduled_end=e0, generated_at=_dt(9, 25),
                              timeline=[{"start": 0.0, "end": 1200.0, "state": "absent"}, {"start": 1200.0, "end": 1500.0, "state": "present"}],
                              prior_status="NOT_ATTENDED_WITHIN_WINDOW")
    assert r6["status"] == "VERY_LATE_ARRIVAL"
    assert r6["lifecycle"] == "SUPERSEDED"

    # 7. Confirmed absence
    r7 = evaluate_class_start(report_id="c7", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 900.0, "state": "absent"}])
    assert r7["status"] == "NOT_ATTENDED_WITHIN_WINDOW"

    # 8. Uncertain teacher role (never classified as confirmed absence)
    r8 = evaluate_class_start(report_id="c8", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 900.0, "state": "unknown"}])
    assert r8["status"] == "UNCERTAIN"

    # 9. Missing footage
    r9 = evaluate_class_start(report_id="c9", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                              timeline=[{"start": 0.0, "end": 900.0, "state": "no_data"}])
    assert r9["status"] == "INSUFFICIENT_FOOTAGE"

    # 10. Teacher already present when recording starts
    r10 = evaluate_class_start(report_id="c10", scheduled_start=s0, scheduled_end=e0, generated_at=gen_after_win,
                               timeline=[{"start": 0.0, "end": 900.0, "state": "present"}],
                               already_present_at_start=True)
    assert r10["status"] == "ON_TIME"
    assert r10["actual_arrival_delay_s"] == 0.0


def test_early_end_mandatory_example_and_edge_cases() -> None:
    s0, e0 = _dt(9, 0), _dt(9, 55)

    # Mandatory example: 09:00-09:55, leaves 09:41 (2460s), returns 09:48 (2880s), stays until 09:55 (3300s)
    mand = evaluate_early_end(
        report_id="e-mand",
        scheduled_start=s0,
        scheduled_end=e0,
        generated_at=e0,
        timeline=[
            {"start": 0.0, "end": 2460.0, "state": "present"},
            {"start": 2460.0, "end": 2880.0, "state": "absent"},
            {"start": 2880.0, "end": 3300.0, "state": "present"},
        ],
    )
    assert mand["status"] == "RETURNED_BEFORE_END"
    assert mand["temporary_absence_seconds"] == 420.0
    assert mand["final_early_departure_s"] == 0.0
    assert mand["durations"]["total_presence_s"] == 2880.0
    assert mand["scheduled_duration_s"] == 3300.0

    # Remains until end -> ENDED_ON_TIME
    r_ok = evaluate_early_end(report_id="e1", scheduled_start=s0, scheduled_end=e0, generated_at=e0,
                              timeline=[{"start": 0.0, "end": 3300.0, "state": "present"}])
    assert r_ok["status"] == "ENDED_ON_TIME"
    assert r_ok["final_early_departure_s"] == 0.0

    # Departure within allowed end grace (3100s in 3300s) -> ENDED_ON_TIME
    r_grace = evaluate_early_end(report_id="e2", scheduled_start=s0, scheduled_end=e0, generated_at=e0,
                                 timeline=[{"start": 0.0, "end": 3100.0, "state": "present"}, {"start": 3100.0, "end": 3300.0, "state": "absent"}])
    assert r_grace["status"] == "ENDED_ON_TIME"
    assert r_grace["final_early_departure_s"] == 0.0

    # Departure before cutoff without return -> ENDED_EARLY_DID_NOT_RETURN when period ended, PROVISIONAL before end
    tl_early = [{"start": 0.0, "end": 2460.0, "state": "present"}, {"start": 2460.0, "end": 3300.0, "state": "absent"}]
    r_prov = evaluate_early_end(report_id="e3a", scheduled_start=s0, scheduled_end=e0, generated_at=_dt(9, 44), timeline=tl_early)
    assert r_prov["status"] == "PROVISIONAL_EARLY_DEPARTURE"
    assert r_prov["lifecycle"] == "PROVISIONAL"
    r_fin = evaluate_early_end(report_id="e3b", scheduled_start=s0, scheduled_end=e0, generated_at=e0, timeline=tl_early)
    assert r_fin["status"] == "ENDED_EARLY_DID_NOT_RETURN"
    assert r_fin["final_early_departure_s"] == 840.0

    # Multiple departures and returns, then leaves again before cutoff -> final_early_departure from final departure
    r_multi = evaluate_early_end(
        report_id="e4",
        scheduled_start=s0,
        scheduled_end=e0,
        generated_at=e0,
        timeline=[
            {"start": 0.0, "end": 600.0, "state": "present"},
            {"start": 600.0, "end": 720.0, "state": "absent"},
            {"start": 720.0, "end": 2000.0, "state": "present"},
            {"start": 2000.0, "end": 2100.0, "state": "inferred"},  # temporary occlusion
            {"start": 2100.0, "end": 2700.0, "state": "present"},
            {"start": 2700.0, "end": 3300.0, "state": "absent"},
        ],
    )
    assert r_multi["temporary_absence_seconds"] == 120.0
    assert r_multi["final_departure_s"] == 2700.0
    assert r_multi["final_early_departure_s"] == 600.0
    assert r_multi["status"] == "ENDED_EARLY_DID_NOT_RETURN"

    # Camera interruption -> INCOMPLETE_MONITORING
    r_gap = evaluate_early_end(report_id="e5", scheduled_start=s0, scheduled_end=e0, generated_at=e0,
                               timeline=[{"start": 0.0, "end": 1800.0, "state": "present"}, {"start": 1800.0, "end": 3300.0, "state": "no_data"}])
    assert r_gap["status"] == "INCOMPLETE_MONITORING"


def test_secure_report_endpoints_and_exports() -> None:
    cls_repo = ClassroomRepository()
    tt_repo = TimetableRepository()
    exp_repo = ExceptionReportRepository()

    room = cls_repo.create_classroom(room_code=f"RPT-{uuid.uuid4().hex[:5]}", department="CS", camera_label="Cam-1")
    now = datetime.now(timezone.utc)
    sched = tt_repo.create_schedule(
        classroom_id=room["id"],
        subject="Networks",
        assigned_faculty="Dr. Test",
        schedule_kind="dated",
        schedule_date=now.date().isoformat(),
        start_time="09:00",
        end_time="09:55",
        timezone_name="UTC",
    )
    occ_id = sched["occurrence"]["id"]
    from classpulse.database import get_engine
    from sqlalchemy.orm import Session as DBSession

    s0 = _dt(9, 0)
    e0 = _dt(9, 55)
    with DBSession(get_engine()) as db, db.begin():
        exp_repo.upsert_with_session(
            db,
            occurrence_id=uuid.UUID(occ_id),
            classroom_id=uuid.UUID(room["id"]),
            report_key=f"late_start_{occ_id}",
            report_type="Class Start Report",
            violation_code="late_start",
            room_code=room["room_code"],
            subject="Networks",
            assigned_faculty="Dr. Test",
            scheduled_start_at=s0,
            scheduled_end_at=e0,
            observed_at=s0 + timedelta(minutes=7),
            confirmed_at=s0 + timedelta(minutes=7, seconds=10),
            evidence_json={"delay_seconds": 420.0, "evidence_frame_url": "javascript:alert(1)"},
            payload_json={"delay_seconds": 420.0, "timeline": [{"start": 0.0, "end": 420.0, "state": "absent"}, {"start": 420.0, "end": 900.0, "state": "present"}]},
        )

    all_reps = [r for r in exp_repo.list_reports() if r["lecture_occurrence_id"] == occ_id]
    rep_id = all_reps[0]["id"]

    # Unauthenticated access must be rejected
    anon = TestClient(app)
    assert anon.get(f"/api/reports/class-start/{rep_id}").status_code == 401
    assert anon.get(f"/api/reports/class-start/{rep_id}/export?format=pdf").status_code == 401

    # Authenticated admin access
    authed = make_authenticated_client(app)
    try:
        detail = authed.get(f"/api/reports/class-start/{rep_id}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["status"] == "LATE_START"
        assert body["identity_verification_status"] == "UNVERIFIED_ROLE_INFERENCE_ONLY"
        assert body["evidence_frame_url"] is None  # javascript: URL stripped

        pdf_res = authed.get(f"/api/reports/class-start/{rep_id}/export?format=pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF")

        csv_res = authed.get(f"/api/reports/class-start/{rep_id}/export?format=csv")
        assert csv_res.status_code == 200
        assert "LATE_START" in csv_res.text

        json_res = authed.get(f"/api/reports/class-start/{rep_id}/export?format=json")
        assert json_res.status_code == 200
        assert json.loads(json_res.text)["report_id"] == body["report_id"]
    finally:
        clear_auth_overrides(app)

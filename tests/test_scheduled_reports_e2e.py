"""End-to-end scheduled Class Start & Early End report persistence and export tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import uuid

from sqlalchemy.orm import Session as DBSession

from classpulse.canonical_reports import evaluate_class_start, evaluate_early_end
from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.database import get_engine
from classpulse.exception_reports import ExceptionReportRepository
from classpulse.server import app
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client


def test_scheduled_combined_reports_persisted_and_exported_from_same_timeline() -> None:
    cls_repo = ClassroomRepository()
    tt_repo = TimetableRepository()
    exp_repo = ExceptionReportRepository()

    room = cls_repo.create_classroom(room_code=f"E2E-{uuid.uuid4().hex[:5]}", department="CSE", camera_label="Cam-E2E")
    today = datetime.now(timezone.utc).date().isoformat()
    sched = tt_repo.create_schedule(
        classroom_id=room["id"],
        subject="Operating Systems",
        assigned_faculty="Dr. Scheduled",
        schedule_kind="dated",
        schedule_date=today,
        start_time="09:00",
        end_time="09:55",
        timezone_name="UTC",
    )
    occ_id = sched["occurrence"]["id"]
    s0 = datetime.fromisoformat(sched["occurrence"]["scheduled_start_at"].replace("Z", "+00:00"))
    e0 = datetime.fromisoformat(sched["occurrence"]["scheduled_end_at"].replace("Z", "+00:00"))

    timeline = [
        {"start": 0.0, "end": 480.0, "state": "absent"},       # 09:00-09:08
        {"start": 480.0, "end": 1800.0, "state": "present"},   # 09:08-09:30
        {"start": 1800.0, "end": 2100.0, "state": "absent"},   # 09:30-09:35
        {"start": 2100.0, "end": 2880.0, "state": "present"},  # 09:35-09:48
        {"start": 2880.0, "end": 3300.0, "state": "absent"},   # 09:48-09:55
    ]

    cs_eval = evaluate_class_start(report_id="cs", scheduled_start=s0, scheduled_end=e0, generated_at=e0, timeline=timeline)
    ee_eval = evaluate_early_end(report_id="ee", scheduled_start=s0, scheduled_end=e0, generated_at=e0, timeline=timeline)
    assert cs_eval["policy_snapshot"] == ee_eval["policy_snapshot"]
    assert cs_eval["status"] == "LATE_START"
    assert ee_eval["status"] == "ENDED_EARLY_DID_NOT_RETURN"

    with DBSession(get_engine()) as db, db.begin():
        exp_repo.upsert_with_session(
            db,
            occurrence_id=uuid.UUID(occ_id),
            classroom_id=uuid.UUID(room["id"]),
            report_key=f"cs_{occ_id}",
            report_type="Class Start Report",
            violation_code="late_start",
            room_code=room["room_code"],
            subject="Operating Systems",
            assigned_faculty="Dr. Scheduled",
            scheduled_start_at=s0,
            scheduled_end_at=e0,
            observed_at=s0 + timedelta(seconds=480),
            confirmed_at=s0 + timedelta(seconds=490),
            evidence_json={"delay_seconds": 480.0},
            payload_json={"delay_seconds": 480.0, "timeline": timeline, "policy_snapshot": cs_eval["policy_snapshot"]},
        )
        exp_repo.upsert_with_session(
            db,
            occurrence_id=uuid.UUID(occ_id),
            classroom_id=uuid.UUID(room["id"]),
            report_key=f"ee_{occ_id}",
            report_type="Early End Report",
            violation_code="early_departure",
            room_code=room["room_code"],
            subject="Operating Systems",
            assigned_faculty="Dr. Scheduled",
            scheduled_start_at=s0,
            scheduled_end_at=e0,
            observed_at=s0 + timedelta(seconds=2880),
            confirmed_at=e0,
            evidence_json={},
            payload_json={"minutes_early": 7.0, "timeline": timeline, "policy_snapshot": ee_eval["policy_snapshot"]},
        )

    reps = [r for r in exp_repo.list_reports() if r["lecture_occurrence_id"] == occ_id]
    cs_id = next(r["id"] for r in reps if r["report_type"] == "Class Start Report")
    ee_id = next(r["id"] for r in reps if r["report_type"] == "Early End Report")

    client = make_authenticated_client(app)
    try:
        cs_api = client.get(f"/api/reports/class-start/{cs_id}")
        ee_api = client.get(f"/api/reports/early-end/{ee_id}")
        assert cs_api.status_code == 200
        assert ee_api.status_code == 200
        cs_body = cs_api.json()
        ee_body = ee_api.json()

        assert cs_body["status"] == "LATE_START"
        assert cs_body["arrival_delay_seconds"] == 480.0
        assert cs_body["delay_beyond_grace_seconds"] == 180.0
        assert cs_body["policy_snapshot"] == ee_body["policy_snapshot"]

        assert ee_body["status"] == "ENDED_EARLY_DID_NOT_RETURN"
        assert ee_body["durations"]["total_presence_s"] == 2100.0
        assert ee_body["durations"]["confirmed_absence_s"] == 1200.0
        assert ee_body["temporary_absence_seconds"] == 300.0
        assert ee_body["left_early_minutes"] == 7.0

        # Verify PDF, CSV, JSON exports match displayed report
        for kind, rid, expected_status in [
            ("class-start", cs_id, "LATE_START"),
            ("early-end", ee_id, "ENDED_EARLY_DID_NOT_RETURN"),
        ]:
            assert client.get(f"/api/reports/{kind}/{rid}/export?format=pdf").content.startswith(b"%PDF")
            assert expected_status in client.get(f"/api/reports/{kind}/{rid}/export?format=csv").text
            assert json.loads(client.get(f"/api/reports/{kind}/{rid}/export?format=json").text)["status"] == expected_status
    finally:
        clear_auth_overrides(app)

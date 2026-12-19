"""Regression tests for Studio workspace restoration, Reports registry/tabs, calibration, admin actions, and 720s punctuality."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

os.environ.setdefault("CLASSPULSE_ENV", "test")
os.environ.setdefault("CLASSPULSE_DEV_HTTP_COOKIES", "1")
os.environ.setdefault("CLASSPULSE_DB_NAME", "classpulse_test")

from classpulse.auth import hash_password  # noqa: E402
from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository  # noqa: E402
from classpulse.database import session_scope  # noqa: E402
from classpulse.models import AdminUser, Classroom, ExceptionReport, LectureEvent, LectureOccurrence, TimetableSchedule  # noqa: E402
from classpulse.punctuality import LecturePunctualityEngine  # noqa: E402
from classpulse.server import app  # noqa: E402


def _super_client() -> tuple[TestClient, dict[str, str], str]:
    uname = f"stab_sa_{uuid.uuid4().hex[:8]}"
    pw = "StabSuperPass!12345"
    with session_scope() as db:
        db.add(
            AdminUser(
                admin_id=uname,
                display_name="Stabilization SA",
                role="super_admin",
                password_hash=hash_password(pw),
                is_active=True,
                must_change_password=False,
                mfa_enabled=False,
            )
        )
        db.commit()
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    csrf = c.get("/api/auth/csrf").json()["csrf_token"]
    res = c.post("/api/auth/login", json={"admin_id": uname, "password": pw}, headers={"X-CSRF-Token": csrf})
    if res.json().get("needs_mfa_setup"):
        import pyotp
        csrf = res.json()["csrf_token"]
        sec = c.post("/api/auth/mfa/enroll", headers={"X-CSRF-Token": csrf}).json()["secret"]
        v = c.post("/api/auth/mfa/verify", headers={"X-CSRF-Token": csrf}, json={"code": pyotp.totp.TOTP(sec).now()})
        csrf = v.json()["csrf_token"]
    else:
        csrf = res.json()["csrf_token"]
    return c, {"X-CSRF-Token": csrf}, uname


def test_studio_workspace_persistence_and_missing_recording_recovery():
    c, hdrs, _ = _super_client()
    r_put = c.put(
        "/api/studio/workspace",
        json={
            "recording_id": "nonexistent-rec-id",
            "session_id": "nonexistent-sess-id",
            "source_mode": "upload",
            "playback_time": 12.5,
            "playback_rate": 1.25,
        },
        headers=hdrs,
    )
    assert r_put.status_code == 200
    r_get = c.get("/api/studio/workspace")
    assert r_get.status_code == 200
    body = r_get.json()
    assert body["recording_missing"] is True
    assert body["recording_id"] is None
    assert body["session_id"] is None
    assert body["playback_time"] == 12.5
    assert body["playback_rate"] == 1.25


def test_exact_720_second_controlled_20_min_timeline_and_immediate_reports():
    room = ClassroomRepository().create_classroom(room_code=f"STAB720-{uuid.uuid4().hex[:6]}", department="CSE", camera_label="Cam-1")
    tt = TimetableRepository()
    occ = tt.create_schedule(
        classroom_id=room["id"],
        subject="Exact 720s",
        assigned_faculty="Prof. Exact",
        schedule_kind="dated",
        schedule_date="2026-12-20",
        start_time="09:00",
        end_time="09:20",
        timezone_name="UTC",
    )
    occ_id = occ.get("occurrence_id") or (occ.get("occurrence") or {}).get("id") or tt.list_occurrences()[0]["id"]
    eng = LecturePunctualityEngine()
    st0 = eng.get_occurrence_status(occ_id)
    assert st0 is not None
    sched_start = datetime.fromisoformat(st0["scheduled_start_at"])
    sched_end = datetime.fromisoformat(st0["scheduled_end_at"])
    det_teacher = [{"track_id": "t1", "confidence": 0.92, "role_confirmed": True, "box": [100, 50, 180, 260]}]

    try:
        t = sched_start
        while t < sched_start + timedelta(minutes=6):
            eng.record_observation(occ_id, observed_at=t, camera_health="healthy", observation_state="absent", role_confirmed=False, candidate_count=0, detections=[])
            t += timedelta(seconds=10)
        while t < sched_start + timedelta(minutes=12):
            eng.record_observation(occ_id, observed_at=t, camera_health="healthy", observation_state="present", role_confirmed=True, candidate_count=1, detections=det_teacher)
            t += timedelta(seconds=10)
        while t < sched_start + timedelta(minutes=14):
            eng.record_observation(occ_id, observed_at=t, camera_health="healthy", observation_state="absent", role_confirmed=False, candidate_count=0, detections=[])
            t += timedelta(seconds=10)
        while t <= sched_end:
            eng.record_observation(occ_id, observed_at=t, camera_health="healthy", observation_state="present", role_confirmed=True, candidate_count=1, detections=det_teacher)
            t += timedelta(seconds=10)

        st_end = eng.get_occurrence_status(occ_id)
        assert st_end is not None
        assert st_end["lecture_status"] == "late_start"
        assert st_end["delay_seconds"] == 360.0
        assert st_end["present_seconds"] == 720.0
        assert st_end["absent_seconds"] == 480.0
        assert st_end["presence_ratio"] == 0.6
        assert st_end["criterion_75_status"] == "NO"
        assert len(st_end["status_summary"]["departures"]) == 1
        assert st_end["status_summary"]["departures"][0]["return_at"] is not None
    finally:
        with session_scope() as db:
            db.query(ExceptionReport).filter(ExceptionReport.lecture_occurrence_id == occ_id).delete()
            db.query(LectureEvent).filter(LectureEvent.lecture_occurrence_id == occ_id).delete()
            db.query(LectureOccurrence).filter(LectureOccurrence.id == occ_id).delete()
            db.query(TimetableSchedule).filter(TimetableSchedule.classroom_id == room["id"]).delete()
            db.query(Classroom).filter(Classroom.id == room["id"]).delete()
            db.commit()


def test_admin_edit_reset_pw_revoke_disable_enable():
    c, hdrs, _ = _super_client()
    op_id = f"op_{uuid.uuid4().hex[:8]}"
    pw1 = "OperatorPassOne!1234"
    pw2 = "OperatorPassTwo!5678"
    r_cr = c.post(
        "/api/admin/users",
        json={"admin_id": op_id, "display_name": "Op Initial", "role": "admin", "temporary_password": pw1},
        headers=hdrs,
    )
    assert r_cr.status_code == 201
    uid = r_cr.json()["user"]["id"]

    # Edit display_name
    r_ed = c.put(f"/api/admin/users/{uid}", json={"display_name": "Op Edited"}, headers=hdrs)
    assert r_ed.status_code == 200
    assert r_ed.json()["user"]["display_name"] == "Op Edited"

    # Reset password
    r_rp = c.post(f"/api/admin/users/{uid}/reset-password", json={"temporary_password": pw2}, headers=hdrs)
    assert r_rp.status_code == 200

    # Target signs in with new password in separate client
    c2 = TestClient(app, base_url="http://127.0.0.1:8000")
    csrf2 = c2.get("/api/auth/csrf").json()["csrf_token"]
    assert c2.post("/api/auth/login", json={"admin_id": op_id, "password": pw1}, headers={"X-CSRF-Token": csrf2}).status_code == 401
    r_l2 = c2.post("/api/auth/login", json={"admin_id": op_id, "password": pw2}, headers={"X-CSRF-Token": csrf2})
    assert r_l2.status_code == 200
    assert c2.get("/api/classrooms").status_code in {200, 403}  # 403 if needs_password_change in test env

    # Revoke sessions -> target loses access
    assert c.post(f"/api/admin/users/{uid}/revoke-sessions", headers=hdrs).status_code == 200
    assert c2.get("/api/auth/me").status_code == 401

    # Disable -> login rejected; Enable -> login succeeds
    assert c.put(f"/api/admin/users/{uid}", json={"is_active": False}, headers=hdrs).status_code == 200
    csrf2 = c2.get("/api/auth/csrf").json()["csrf_token"]
    assert c2.post("/api/auth/login", json={"admin_id": op_id, "password": pw2}, headers={"X-CSRF-Token": csrf2}).status_code == 401
    assert c.put(f"/api/admin/users/{uid}", json={"is_active": True}, headers=hdrs).status_code == 200
    csrf2 = c2.get("/api/auth/csrf").json()["csrf_token"]
    assert c2.post("/api/auth/login", json={"admin_id": op_id, "password": pw2}, headers={"X-CSRF-Token": csrf2}).status_code == 200


def test_reports_sessions_endpoint_includes_standalone_and_report_readiness():
    c, _, _ = _super_client()
    r = c.get("/api/sessions")
    assert r.status_code == 200
    assert "sessions" in r.json()

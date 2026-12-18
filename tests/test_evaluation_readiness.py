"""Regression tests for Evaluation Mode auth, calibration status persistence, dated scheduling, and webcam removal."""
import uuid
import pytest
from fastapi.testclient import TestClient

from classpulse.auth import is_demo_mode_enabled, is_evaluation_mode_enabled, seed_evaluation_accounts
from classpulse.server import _verify_demo_loopback_bind, app


def _client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def _csrf_headers(client: TestClient) -> dict[str, str]:
    r = client.get("/api/auth/csrf")
    assert r.status_code == 200
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def test_evaluation_mode_auth_rbac_logout_and_isolation(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_EVALUATION_MODE", "1")
    monkeypatch.setenv("CLASSPULSE_DEMO_MODE", "1")  # Evaluation mode must override demo mode
    assert is_evaluation_mode_enabled() is True
    assert is_demo_mode_enabled() is False
    seed_evaluation_accounts()

    # Non-loopback host rejected (TrustedHostMiddleware 400 or loopback guard 401/403)
    c_remote = TestClient(app, base_url="http://evil.example.com:8000")
    assert c_remote.get("/api/auth/me").status_code in {400, 401, 403}

    # Wrong password rejected
    c = _client()
    hdrs = _csrf_headers(c)
    assert c.post("/api/auth/login", json={"admin_id": "admin", "password": "wrong"}, headers=hdrs).status_code == 401

    # admin / admin123 succeeds with no MFA and cannot access super_admin endpoints
    r_adm = c.post("/api/auth/login", json={"admin_id": "admin", "password": "admin123"}, headers=hdrs)
    assert r_adm.status_code == 200
    assert r_adm.json()["fully_authenticated"] is True
    assert r_adm.json()["needs_mfa_setup"] is False
    assert r_adm.json()["needs_mfa_verify"] is False
    assert c.get("/api/admin/users").status_code == 403

    # Logout revokes session (use rotated post-login CSRF token)
    adm_hdrs = {"X-CSRF-Token": r_adm.json()["csrf_token"]}
    assert c.post("/api/auth/logout", headers=adm_hdrs).status_code == 200
    assert c.get("/api/auth/me").status_code == 401

    # superadmin / superadmin123 succeeds with no MFA and can access /api/admin/users
    c2 = _client()
    hdrs2 = _csrf_headers(c2)
    r_sup = c2.post("/api/auth/login", json={"admin_id": "superadmin", "password": "superadmin123"}, headers=hdrs2)
    assert r_sup.status_code == 200
    assert r_sup.json()["fully_authenticated"] is True
    assert c2.get("/api/admin/users").status_code == 200

    # Refuses activation in production
    monkeypatch.setenv("CLASSPULSE_ENV", "production")
    assert is_evaluation_mode_enabled() is False
    with pytest.raises(RuntimeError, match="production"):
        _verify_demo_loopback_bind()


def test_calibration_persistence_and_partial_status(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_EVALUATION_MODE", "1")
    seed_evaluation_accounts()
    c = _client()
    hdrs = _csrf_headers(c)
    r_adm = c.post("/api/auth/login", json={"admin_id": "admin", "password": "admin123"}, headers=hdrs)
    assert r_adm.status_code == 200
    hdrs = {"X-CSRF-Token": r_adm.json()["csrf_token"]}

    code = f"CAL-{uuid.uuid4().hex[:6].upper()}"
    r_cr = c.post("/api/classrooms", json={"room_code": code, "department": "CSE", "camera_label": "Cam-1"}, headers=hdrs)
    assert r_cr.status_code == 201
    cid = r_cr.json()["id"]
    assert r_cr.json()["calibrated"] is False
    assert r_cr.json()["calibration_status"] == "uncalibrated"

    try:
        # Partial calibration (seating_zone only, no teaching_zone)
        r_part = c.put(
            f"/api/classrooms/{cid}/calibration",
            json={"seating_zone": [[0.1, 0.5], [0.9, 0.5], [0.9, 0.9], [0.1, 0.9]]},
            headers=hdrs,
        )
        assert r_part.status_code == 200
        assert r_part.json()["calibrated"] is False
        assert r_part.json()["calibration_status"] == "partially_calibrated"

        # Full calibration (teaching_zone included)
        r_full = c.put(
            f"/api/classrooms/{cid}/calibration",
            json={"teaching_zone": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.5], [0.1, 0.5]]},
            headers=hdrs,
        )
        assert r_full.status_code == 200
        assert r_full.json()["calibrated"] is True
        assert r_full.json()["calibration_status"] == "calibrated"

        # Reload classroom list and confirm persistence
        rooms = c.get("/api/classrooms").json()["classrooms"]
        match = next(r for r in rooms if r["id"] == cid)
        assert match["calibrated"] is True
        assert match["calibration_status"] == "calibrated"
    finally:
        c.delete(f"/api/classrooms/{cid}", headers=hdrs)


def test_dated_lecture_and_recurring_scheduling_without_schedule_id(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_EVALUATION_MODE", "1")
    seed_evaluation_accounts()
    c = _client()
    hdrs = _csrf_headers(c)
    r_adm = c.post("/api/auth/login", json={"admin_id": "admin", "password": "admin123"}, headers=hdrs)
    assert r_adm.status_code == 200
    hdrs = {"X-CSRF-Token": r_adm.json()["csrf_token"]}

    code = f"SCH-{uuid.uuid4().hex[:6].upper()}"
    cid = c.post("/api/classrooms", json={"room_code": code, "department": "AI", "camera_label": "Cam-1"}, headers=hdrs).json()["id"]
    try:
        # Dated lecture without schedule_id
        r_dated = c.post(
            "/api/timetable/schedules",
            json={
                "classroom_id": cid,
                "subject": "Deep Learning",
                "assigned_faculty": "Prof. A",
                "schedule_kind": "dated",
                "schedule_date": "2026-12-20",
                "start_time": "09:00",
                "end_time": "10:00",
                "timezone": "Asia/Kolkata",
            },
            headers=hdrs,
        )
        assert r_dated.status_code == 201

        # Recurring lecture + occurrence
        r_rec = c.post(
            "/api/timetable/schedules",
            json={
                "classroom_id": cid,
                "subject": "Linear Algebra",
                "assigned_faculty": "Prof. B",
                "schedule_kind": "recurring",
                "day_of_week": 1,
                "start_time": "11:00",
                "end_time": "12:00",
                "timezone": "Asia/Kolkata",
            },
            headers=hdrs,
        )
        assert r_rec.status_code == 201
        sid = r_rec.json().get("id") or r_rec.json()["schedule"]["id"]
        r_occ = c.post(
            "/api/timetable/occurrences",
            json={"schedule_id": sid, "occurrence_date": "2026-12-22"},
            headers=hdrs,
        )
        assert r_occ.status_code == 201
    finally:
        c.delete(f"/api/classrooms/{cid}", headers=hdrs)


def test_webcam_removed_from_studio_and_redirects(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_EVALUATION_MODE", "1")
    c = _client()
    r_studio = c.get("/studio")
    assert r_studio.status_code == 200
    assert 'data-source="webcam"' not in r_studio.text
    assert 'id="cp-controls-webcam"' not in r_studio.text
    r_wc = c.get("/studio/webcam", follow_redirects=False)
    assert r_wc.status_code == 307
    assert r_wc.headers["location"] == "/studio/upload"

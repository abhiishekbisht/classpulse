"""Regression & stabilization tests covering QA findings BUG-01..BUG-04 and Phase 2-10 edge cases."""
import uuid
from fastapi.testclient import TestClient
import pytest

from classpulse.server import app
from classpulse.recordings import RecordingError, UploadCoordinator


def _demo_client() -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def test_corrupted_xlsx_and_binary_csv_return_422_not_500(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_DEMO_MODE", "1")
    client = _demo_client()

    r_xlsx = client.post(
        "/api/classrooms/import/preview",
        files={"file": ("corrupted.xlsx", b"not a zip archive", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_xlsx.status_code == 422

    r_tt_xlsx = client.post(
        "/api/timetable/import/preview",
        files={"file": ("corrupted.xlsx", b"not a zip archive", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r_tt_xlsx.status_code == 422

    r_csv_bin = client.post(
        "/api/classrooms/import/preview",
        files={"file": ("binary.csv", b"\xff\xfe\x00\x80", "text/csv")},
    )
    assert r_csv_bin.status_code == 422

    r_csv_empty = client.post(
        "/api/classrooms/import/preview",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert r_csv_empty.status_code == 422


def test_demo_mode_ignores_stale_session_cookie(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_DEMO_MODE", "1")
    client = _demo_client()
    r = client.get("/api/auth/me", cookies={"classpulse_session": "stale_invalid_token"})
    assert r.status_code == 200
    assert r.json()["demo_mode"] is True


def test_classroom_timetable_calibration_and_consolidated_exports(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_DEMO_MODE", "1")
    client = _demo_client()
    code = f"STAB-{uuid.uuid4().hex[:6].upper()}"

    # Create with whitespace + RTSP secret masking
    r = client.post(
        "/api/classrooms",
        json={
            "room_code": f"  {code}  ",
            "department": "QA",
            "camera_label": "Cam-QA",
            "stream_url": "rtsp://admin:TopSecret123@127.0.0.1:8554/stream",
        },
    )
    assert r.status_code == 201
    assert "TopSecret123" not in r.text
    cid = r.json()["id"]

    try:
        # Duplicate code & whitespace code
        assert client.post("/api/classrooms", json={"room_code": code, "department": "QA", "camera_label": "Cam-2"}).status_code == 409
        assert client.post("/api/classrooms", json={"room_code": "   ", "department": "QA", "camera_label": "Cam-2"}).status_code == 422

        # Invalid & valid calibration
        assert client.put(f"/api/classrooms/{cid}/calibration", json={"teaching_zone": [[0.1, 0.1], [0.5, 0.5]]}).status_code == 422
        assert client.put(
            f"/api/classrooms/{cid}/calibration",
            json={"teaching_zone": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.6], [0.1, 0.6]]},
        ).status_code == 200

        # Timetable validation
        assert client.post(
            "/api/timetable/schedules",
            json={
                "classroom_id": cid, "subject": "QA", "assigned_faculty": "Prof QA",
                "schedule_kind": "dated", "schedule_date": "2026-12-22",
                "start_time": "12:00", "end_time": "11:00",
            },
        ).status_code == 422

        r_tt = client.post(
            "/api/timetable/schedules",
            json={
                "classroom_id": cid, "subject": "QA", "assigned_faculty": "Prof QA",
                "schedule_kind": "dated", "schedule_date": "2026-12-22",
                "start_time": "10:00", "end_time": "11:00",
            },
        )
        assert r_tt.status_code == 201

        assert client.post(
            "/api/timetable/schedules",
            json={
                "classroom_id": cid, "subject": "Overlap", "assigned_faculty": "Prof B",
                "schedule_kind": "dated", "schedule_date": "2026-12-22",
                "start_time": "10:30", "end_time": "11:30",
            },
        ).status_code == 409

        # Consolidated exports
        pdf = client.get("/api/lecture-history/consolidated.pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        csv_res = client.get("/api/lecture-history/consolidated.csv")
        assert csv_res.status_code == 200
    finally:
        client.delete(f"/api/classrooms/{cid}")


def test_upload_reservation_preserves_disk_safety_and_low_storage_rejection(monkeypatch, tmp_path):
    coordinator = UploadCoordinator()
    monkeypatch.setattr(
        "classpulse.recordings.shutil.disk_usage",
        lambda _path: type("Usage", (), {"free": 100})(),
    )
    with pytest.raises(RecordingError) as exc:
        coordinator.begin(tmp_path, 50, 60, max_concurrent=2)
    assert exc.value.status == 507
    assert coordinator.state()["active"] == 0
    assert not list(tmp_path.iterdir()) or all(path.name != ".partial-test" for path in tmp_path.iterdir())


def test_live_feed_and_upload_validation(monkeypatch):
    monkeypatch.setenv("CLASSPULSE_DEMO_MODE", "1")
    client = _demo_client()
    assert client.post("/api/live-feed/connect", json={"rtsp_url": "http://bad.example.com", "camera_label": "Bad"}).status_code == 422
    assert client.post("/api/recordings/upload", files={"file": ("evil.txt", b"text", "text/plain")}).status_code == 422
    assert client.post("/api/recordings/upload", files={"file": ("empty.mp4", b"", "video/mp4")}).status_code == 422

"""Regression tests for report export readiness, atomic writes, failure recovery, and concurrency."""
from __future__ import annotations

import concurrent.futures
import os
import time
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

os.environ.setdefault("CLASSPULSE_ENV", "test")
os.environ.setdefault("CLASSPULSE_DEV_HTTP_COOKIES", "1")
os.environ.setdefault("CLASSPULSE_DB_NAME", "classpulse_test")

from classpulse.analysis_report import generate_report  # noqa: E402
from classpulse.auth import hash_password  # noqa: E402
from classpulse.database import session_scope  # noqa: E402
from classpulse.models import AdminUser  # noqa: E402
from classpulse.monitor import Monitor  # noqa: E402
from classpulse.repositories import StudioRepository  # noqa: E402
from classpulse.server import ROOT, app  # noqa: E402
from classpulse.session import Phase, Session  # noqa: E402


def _auth_client() -> tuple[TestClient, dict[str, str]]:
    uname = f"race_{uuid.uuid4().hex[:8]}"
    with session_scope() as db:
        db.add(
            AdminUser(
                admin_id=uname,
                display_name="Race Admin",
                role="admin",
                password_hash=hash_password("RaceTestPass!12345"),
                is_active=True,
                must_change_password=False,
                mfa_enabled=False,
            )
        )
        db.commit()
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    csrf = c.get("/api/auth/csrf").json()["csrf_token"]
    res = c.post(
        "/api/auth/login",
        json={"admin_id": uname, "password": "RaceTestPass!12345"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200 and res.json().get("fully_authenticated") is True
    return c, {"X-CSRF-Token": res.json()["csrf_token"]}


def _seed_session(lifecycle: str = "FINALIZING", report_status: str = "generating") -> str:
    sid = str(uuid.uuid4())
    repo = StudioRepository()
    repo.create_analysis(sid, None, model_profile="hybrid_g", source_type="live_feed")
    snap = {
        "session_id": sid,
        "source_id": None,
        "source_mode": "live_feed",
        "lifecycle": lifecycle,
        "report_ready": lifecycle == "COMPLETED" and report_status == "ready",
        "report_status": report_status,
        "analysis_complete": lifecycle == "FINALIZING",
        "expected_observation_count": 2,
        "duration": 2.0,
        "elapsed": 2.0,
        "frame_width": 320,
        "frame_height": 240,
        "model_version": "E02 + YOLO11n",
        "model_sha256": "deadbeef",
        "performance": {"configuration": {"sampling_fps": 5}, "actual_device": "cpu"},
    }
    repo.save_snapshot(snap)
    repo.append_observations(
        sid,
        [
            {
                "seq": 0,
                "source_video_seconds": 0.0, "elapsed": 0.0,
                "confidence": 0.91,
                "candidate_count": 1,
                "role_confirmed": True,
                "observation_state": "present",
                "camera_health": "healthy",
                "detections": [],
            },
            {
                "seq": 1,
                "source_video_seconds": 0.2, "elapsed": 0.2,
                "confidence": 0.92,
                "candidate_count": 1,
                "role_confirmed": True,
                "observation_state": "present",
                "camera_health": "healthy",
                "detections": [],
            },
        ],
    )
    return sid


def test_slow_pdf_keeps_finalizing_until_ready_and_immediate_export_succeeds():
    c, _ = _auth_client()
    sid = _seed_session("RUNNING", "generating")

    class _FakeChannel:
        evidence = []
        render_seconds = 0.0
        count = 0
        def flush(self): pass
        def finish(self, _phase): pass

    class _FakeSession:
        def __init__(self, session_id):
            self.id = session_id
            self.root = ROOT
            self.phase = Phase.FINALIZING
            self.preview_channel = _FakeChannel()
            self.metadata = {"analysis_mode": "live"}
            self.fusion = None
            snapshot = StudioRepository().analysis_snapshot(session_id)
            assert snapshot is not None
            self.snapshot: dict[str, Any] = snapshot
            self.sync_punctuality = None
        def run(self, _frames):
            self.phase = Phase.FINALIZING
            self.snapshot.update(lifecycle="FINALIZING", analysis_complete=True, expected_observation_count=2)
            StudioRepository().save_snapshot(self.snapshot)
        def adopt_completion(self, snapshot):
            self.snapshot = snapshot
            self.phase = Phase.COMPLETED
        def mark_failed(self, exc, *, default_stage):
            self.phase = Phase.FAILED
            self.snapshot = StudioRepository().analysis_snapshot(self.id) or self.snapshot


    orig_gen = generate_report
    def slow_gen(root, identifier, channel=None, **kwargs):
        time.sleep(0.25)
        return orig_gen(root, identifier, channel, **kwargs)

    fsess = _FakeSession(sid)
    with patch("classpulse.analysis_report.generate_report", side_effect=slow_gen):
        import threading
        t = threading.Thread(target=Monitor.execute, args=(fsess, []))
        t.start()
        time.sleep(0.05)
        # While PDF is still generating, lifecycle must NOT be COMPLETED yet
        st_mid = c.get(f"/api/monitor/{sid}").json()
        assert st_mid["lifecycle"] in ("RUNNING", "FINALIZING")
        t.join(timeout=10)

    st_done = c.get(f"/api/monitor/{sid}").json()
    assert st_done["lifecycle"] == "COMPLETED"
    assert st_done["report_ready"] is True
    assert st_done["report_status"] == "ready"
    # Immediate export must succeed for all formats
    for url in (f"/api/monitor/{sid}/report", f"/api/monitor/{sid}/report.pdf", f"/api/monitor/{sid}/report.csv", f"/api/monitor/{sid}/report.json"):
        r = c.get(url)
        assert r.status_code == 200, f"{url} returned {r.status_code}"


def test_concurrent_export_requests_after_interrupted_finalization_or_restart():
    c, _ = _auth_client()
    # Simulate app restart during finalization: FINALIZING in DB, no files on disk
    sid = _seed_session("FINALIZING", "generating")
    out_dir = ROOT / "private-data/outputs" / sid
    out_dir.mkdir(exist_ok=True, parents=True)
    (out_dir / "report.json").write_text('{"partial": true}')

    def fetch_fmt(ext):
        return c.get(f"/api/monitor/{sid}/report.{ext}").status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(fetch_fmt, ["json", "pdf", "csv", "json", "pdf", "csv"]))
    assert all(code == 200 for code in codes), f"Expected all 200, got {codes}"
    assert (out_dir / "report.json").is_file()
    assert (out_dir / "report.pdf").is_file()
    assert (out_dir / "observations.csv").is_file()
    finished = StudioRepository().analysis_snapshot(sid)
    assert finished is not None
    assert len([r for r in finished["reports"] if r["type"] == "Final lecture summary"]) == 1
    assert '"partial": true' not in (out_dir / "report.json").read_text()


def test_report_generation_failure_and_retry_recovery():
    c, hdrs = _auth_client()
    sid = _seed_session("RUNNING", "generating")

    class _FakeChannel:
        evidence = []
        render_seconds = 0.0
        count = 0
        def flush(self): pass
        def finish(self, _phase): pass

    class _FakeSession:
        def __init__(self, session_id):
            self.id = session_id
            self.root = ROOT
            self.phase = Phase.FINALIZING
            self.preview_channel = _FakeChannel()
            self.metadata = {"analysis_mode": "live"}
            self.fusion = None
            snapshot = StudioRepository().analysis_snapshot(session_id)
            assert snapshot is not None
            self.snapshot: dict[str, Any] = snapshot
            self.sync_punctuality = None
        def run(self, _frames):
            self.phase = Phase.FINALIZING
            self.snapshot.update(lifecycle="FINALIZING", analysis_complete=True, expected_observation_count=2)
            StudioRepository().save_snapshot(self.snapshot)
        def adopt_completion(self, snapshot):
            self.snapshot = snapshot
            self.phase = Phase.COMPLETED
        def mark_failed(self, exc, *, default_stage):
            self.phase = Phase.FAILED
            self.snapshot = StudioRepository().analysis_snapshot(self.id) or self.snapshot


    fsess = _FakeSession(sid)
    with patch("classpulse.analysis_report.generate_report", side_effect=RuntimeError("simulated pdf failure")):
        Monitor.execute(fsess, [])

    st_fail = c.get(f"/api/monitor/{sid}").json()
    assert st_fail["lifecycle"] == "FAILED"
    assert st_fail["report_ready"] is False
    assert st_fail["report_status"] == "failed"
    assert "simulated pdf failure" in (st_fail.get("report_error") or "")
    assert c.get(f"/api/monitor/{sid}/report").status_code == 409

    # Retry succeeds idempotently
    r_retry = c.post(f"/api/monitor/{sid}/report/retry", headers=hdrs)
    assert r_retry.status_code == 200
    assert r_retry.json()["report_ready"] is True
    assert c.get(f"/api/monitor/{sid}/report").status_code == 200
    assert c.get(f"/api/monitor/{sid}/report.pdf").status_code == 200

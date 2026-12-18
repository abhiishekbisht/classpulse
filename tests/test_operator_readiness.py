"""Test policy administration and preserve report artifacts during retention."""
from datetime import datetime, timedelta, timezone
import hashlib
from uuid import UUID, uuid4
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from classpulse import server
from classpulse.api import timetable
from classpulse.auth import require_admin
from classpulse.data_management import retention_cleanup
from classpulse.models import AnalysisSession, SecurityAuditLog
from classpulse.monitoring_policy import policy_revisions
from classpulse.punctuality import ScheduledLectureMonitor
from classpulse.repositories import StudioRepository
from tests.auth_test_helper import make_test_auth_context


def test_monitoring_policy_requires_super_admin_and_recent_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(timetable, "ROOT", tmp_path)
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server.scheduled_monitor, "start", lambda: None)
    policy = dict(arrival_grace_seconds=301, arrival_window_seconds=900, arrival_confirmation_seconds=10,
                  early_end_cutoff_seconds=300, departure_confirmation_seconds=120, presence_criterion=.75)
    with TestClient(server.app, base_url="http://127.0.0.1:8000") as client:
        assert client.put("/api/timetable/policy", json=policy).status_code == 401
        operator = make_test_auth_context("admin")
        monkeypatch.setitem(server.app.dependency_overrides, require_admin, lambda: operator)
        assert client.put("/api/timetable/policy", json=policy).status_code == 403
        owner = make_test_auth_context()
        owner.session.recent_auth_at = datetime.now(timezone.utc) - timedelta(hours=1)
        monkeypatch.setitem(server.app.dependency_overrides, require_admin, lambda: owner)
        assert client.put("/api/timetable/policy", json=policy).status_code == 403
        owner.session.recent_auth_at = datetime.now(timezone.utc)
        assert client.put("/api/timetable/policy", json={**policy, "arrival_window_seconds": 120}).status_code == 422
        first = client.put("/api/timetable/policy", json=policy)
        assert first.status_code == 200 and first.json()["revision"] == 1
        assert client.put("/api/timetable/policy", json=policy).json() == first.json()
        assert client.get("/api/timetable/policy").json()["policy"] == policy
    revisions = policy_revisions(tmp_path)
    assert len(revisions) == 1 and revisions[0]["changed_by"] == owner.user.admin_id


def test_retention_preserves_verified_exports_and_audits_cleanup(tmp_path):
    repo = StudioRepository()
    sid = uuid4().hex
    actor = f"retention-{uuid4().hex}"
    folder = tmp_path / "private-data/outputs" / sid
    folder.mkdir(parents=True)
    csv = b"seq,elapsed,observation_state\n1,0,unknown\n"
    files = {"observations.csv": csv, "report.json": b"{}", "report.pdf": b"%PDF", "evidence-00.jpg": b"frame"}
    for name, content in files.items():
        (folder / name).write_bytes(content)
    stale = folder / ".report.json.tmp-123"
    stale.write_text("partial")
    repo.create_analysis(sid, None, source_type="webcam")
    repo.save_snapshot(dict(session_id=sid, lifecycle="COMPLETED", report_ready=True, report_validation={
        "artifacts": {"observations.csv": {"bytes": len(csv), "sha256": hashlib.sha256(csv).hexdigest()}},
    }))
    repo.append_observations(sid, [{"seq": 1, "elapsed": 0, "observation_state": "unknown"}])
    with repo.engine.begin() as conn:
        conn.execute(update(AnalysisSession).where(AnalysisSession.id == UUID(sid))
                     .values(created_at=datetime.now(timezone.utc) - timedelta(days=400)))

    preview = retention_cleanup(root=tmp_path, dry_run=True)
    assert preview["estimated_observation_rows"] == 1 and preview["estimated_artifact_files"] == 1
    assert stale.exists() and repo.observation_count(sid) == 1
    result = retention_cleanup(root=tmp_path, dry_run=False, actor_id=actor)
    assert result["removed_observations"] == 1 and result["removed_artifact_files"] == 1
    assert not stale.exists()
    assert {name: (folder / name).read_bytes() for name in files} == files
    assert retention_cleanup(root=tmp_path)["estimated_observation_rows"] == 0
    with Session(repo.engine) as db:
        entry = db.scalar(select(SecurityAuditLog).where(SecurityAuditLog.actor_admin_id == actor))
        assert entry is not None and entry.action == "retention_cleanup"


def test_idle_retention_preview_does_not_delete_and_runs_at_most_daily(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("classpulse.data_management.retention_cleanup", lambda **kwargs: calls.append(kwargs))
    scheduler = ScheduledLectureMonitor(live_feed=SimpleNamespace(root=tmp_path), webcam=None, monitor=None)
    now = datetime(2077, 11, 4, 3, tzinfo=timezone.utc)
    monkeypatch.delenv("CLASSPULSE_AUTO_RETENTION", raising=False)
    scheduler._idle_retention(now)
    assert not calls
    monkeypatch.setenv("CLASSPULSE_AUTO_RETENTION", "preview")
    scheduler._idle_retention(now)
    scheduler._idle_retention(now + timedelta(hours=1))
    assert len(calls) == 1 and calls[0]["dry_run"] is True and calls[0]["audit_preview"] is True

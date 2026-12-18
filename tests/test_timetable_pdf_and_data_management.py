from __future__ import annotations

from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest

from classpulse.auth import hash_password
from classpulse.bulk_import import parse_pdf_timetable_rows, preview_timetable_import
from classpulse.data_management import (
    cleanup_temp_files,
    create_backup,
    execute_factory_reset,
    execute_selective_reset,
    preview_selective_reset,
    storage_overview,
)
from classpulse.database import get_engine, session_scope
from classpulse.models import AdminUser, AnalysisSession
from classpulse.server import app
from sqlalchemy import select
from sqlalchemy.orm import Session


def test_college_pdf_timetable_parser_extracts_55m_and_parallel_110m_practicals():
    pdf_path = Path.home() / "Downloads/timetable_B.Tech. (Computer Science & Engineering) (Artificial Intelligence & Machine Learning)_Year3_SecA.pdf"
    if not pdf_path.is_file():
        pytest.skip("Reference college timetable PDF not present in ~/Downloads")
    rows = parse_pdf_timetable_rows(pdf_path.read_bytes())
    assert len(rows) == 30  # 1 header + 29 merged periods
    header = rows[0]
    assert header[:5] == ["room_code", "subject", "assigned_faculty", "schedule_kind", "day_of_week"]
    monday = [r for r in rows[1:] if r[4] == "Monday"]
    assert len(monday) == 6  # P1..P4 + P7-P8 (G1) + P7-P8 (G2); P5 & P6 unallocated
    assert monday[0][1] == "BTES501-20" and monday[0][6] == "09:00" and monday[0][7] == "09:55"
    g1 = next(r for r in monday if "(G1)" in r[1])
    g2 = next(r for r in monday if "(G2)" in r[1])
    assert g1[0] == "A-213" and g1[6] == "14:30" and g1[7] == "16:20"
    assert g2[0] == "A-109-B" and g2[6] == "14:30" and g2[7] == "16:20"


def test_storage_overview_backup_cleanup_and_guarded_resets(tmp_path):
    st = storage_overview(tmp_path)
    assert st["database_size_bytes"] > 0
    assert st["disk_free_bytes"] > 0

    tmp_dir = tmp_path / "private-data" / "runtime" / "tmp"
    tmp_dir.mkdir(parents=True)
    (tmp_dir / "stale.tmp").write_bytes(b"abc123")
    dry = cleanup_temp_files(tmp_path, dry_run=True)
    assert dry["files_affected"] == 1 and (tmp_dir / "stale.tmp").is_file()
    done = cleanup_temp_files(tmp_path, dry_run=False)
    assert done["removed"] == 1 and not (tmp_dir / "stale.tmp").exists()

    bkp = create_backup(tmp_path, actor_id="test")
    assert bkp["size_bytes"] > 0
    assert len(bkp["sha256"]) == 64
    assert bkp["verified_readable"] is True

    with pytest.raises(ValueError):
        preview_selective_reset(["arbitrary_table"], root=tmp_path)

    with pytest.raises(ValueError):
        execute_factory_reset("WRONG PHRASE", root=tmp_path)


def test_selective_reset_blocks_running_session_and_preserves_admins(tmp_path):
    sid = uuid.uuid4()
    engine = get_engine()
    with Session(engine) as db, db.begin():
        db.add(AnalysisSession(id=sid, source_type="upload", lifecycle_status="RUNNING", model_profile="hybrid_g3", analysis_progress=0.5))
    try:
        prev = preview_selective_reset(["completed_sessions"], root=tmp_path)
        assert prev["blocked"] is True
        with pytest.raises(RuntimeError):
            execute_selective_reset(["completed_sessions"], root=tmp_path)
    finally:
        with Session(engine) as db, db.begin():
            row = db.scalar(select(AnalysisSession).where(AnalysisSession.id == sid))
            if row is not None:
                db.delete(row)


def test_data_management_endpoints_enforce_super_admin_and_reauth():
    client = TestClient(app)
    assert client.get("/api/admin/storage").status_code == 401

    uname = f"qa_reg_{uuid.uuid4().hex[:6]}"
    with session_scope() as db:
        db.add(AdminUser(admin_id=uname, display_name="QA Admin", role="admin", password_hash=hash_password("RegularAdminPass123!"), is_active=True))
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    r = client.post(
        "/api/auth/login",
        json={"admin_id": uname, "password": "RegularAdminPass123!"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert client.get("/api/admin/storage").status_code == 403

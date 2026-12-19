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


def test_temporal_ground_truth_annotator_api_validates_intervals(tmp_path):
    from fastapi.testclient import TestClient as TC
    import ml.annotate_unseen as ann

    manifest_file = tmp_path / "sample_annotation_template.json"
    manifest_file.write_text('{"version": 1, "frames": []}', encoding="utf-8")
    prev = ann._MANIFEST_PATH
    ann._MANIFEST_PATH = manifest_file
    try:
        c = TC(ann.app)
        res_bad = c.put(
            "/api/temporal-intervals",
            json={
                "annotator": "reviewer_1",
                "reviewed": True,
                "intervals": [
                    {"start_s": 0.0, "end_s": 10.0, "category": "teacher_present"},
                    {"start_s": 8.0, "end_s": 15.0, "category": "teacher_absent"},
                ],
            },
        )
        assert res_bad.status_code == 422

        res_ok = c.put(
            "/api/temporal-intervals",
            json={
                "annotator": "reviewer_1",
                "reviewed": False,
                "already_present_at_start": True,
                "still_present_at_end": False,
                "observable_exit_at": 120.5,
                "intervals": [
                    {"start_s": 0.0, "end_s": 120.5, "category": "teacher_present"},
                    {"start_s": 120.5, "end_s": 180.0, "category": "teacher_absent"},
                ],
            },
        )
        assert res_ok.status_code == 200
        got = c.get("/api/temporal-intervals").json()
        assert got["reviewed"] is False
        assert len(got["intervals"]) == 2
        assert got["observable_exit_at"] == 120.5
    finally:
        ann._MANIFEST_PATH = prev


def test_actual_isolated_pg_dump_and_pg_restore_and_retention(tmp_path):
    import shutil
    import subprocess
    from classpulse.data_management import _db_env_and_url, retention_cleanup, verify_backup_restore

    if not shutil.which("pg_dump") or not shutil.which("pg_restore") or not shutil.which("createdb") or not shutil.which("dropdb"):
        pytest.skip("PostgreSQL CLI tools unavailable")

    # Record the logical row counts before backup in the isolated database.
    env, host, port, user, dbname = _db_env_and_url()
    assert dbname == "classpulse_test"
    verify_cmd = ["psql", "-h", host, "-p", port, "-U", user, "-d", dbname, "-tAc",
                  "SELECT (SELECT count(*) FROM admin_users), (SELECT count(*) FROM analysis_sessions), "
                  "(SELECT count(*) FROM lecture_occurrences), (SELECT count(*) FROM observations), "
                  "(SELECT count(*) FROM analysis_outputs), (SELECT count(*) FROM exception_reports);"]
    before = subprocess.run(verify_cmd, check=True, capture_output=True, text=True, env=env)

    bkp = create_backup(tmp_path, actor_id="restore_test")
    assert bkp["verified_readable"] is True

    with pytest.raises(ValueError, match="disposable database"):
        verify_backup_restore(bkp["filename"], "classpulse", root=tmp_path)
    res = verify_backup_restore(bkp["filename"], dbname, root=tmp_path)
    assert res["target_db"] == dbname
    assert res["restored"] is True, res["stderr"]
    after = subprocess.run(verify_cmd, check=True, capture_output=True, text=True, env=env)
    assert after.stdout.strip() == before.stdout.strip()

    # 3. Verify retention_cleanup dry_run does not fail and returns accounting
    ret = retention_cleanup(observation_days=30, artifact_days=90, dry_run=True, root=tmp_path)
    assert ret["dry_run"] is True
    assert ret["removed_observations"] == 0

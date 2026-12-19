"""Secure administrative Data & Storage Management: inspection, pg_dump backup, retention, and guarded resets."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from .database import get_engine
from .models import (
    AnalysisOutput,
    AnalysisSession,
    ExceptionReport,
    LectureEvent,
    Observation,
    Recording,
    SecurityAuditLog,
)
from .pipeline_errors import log_failure
from .report_completion import artifact_verified, output_folder

ROOT = Path(__file__).resolve().parents[1]
_RESET_LOCK = threading.Lock()
ALLOWED_SCOPES = {"observations", "completed_sessions", "reports", "recordings", "temp_files"}


def _safe_delete_children(target_dir: Path, allowed_root: Path) -> tuple[int, int, list[str]]:
    """Safely delete files/subdirs inside target_dir without following symlinks or escaping allowed_root."""
    base = target_dir.resolve()
    root_res = allowed_root.resolve()
    if not base.exists() or not base.is_relative_to(root_res):
        return 0, 0, []
    removed = 0
    reclaimed = 0
    failed: list[str] = []
    # Delete files first, deepest first, never following symlinks
    entries = sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True)
    for item in entries:
        try:
            if item.is_symlink():
                item.unlink(missing_ok=True)
                removed += 1
                continue
            resolved = item.resolve()
            if not resolved.is_relative_to(base):
                failed.append(str(item))
                continue
            if item.is_file():
                sz = item.stat().st_size
                item.unlink()
                removed += 1
                reclaimed += sz
            elif item.is_dir():
                try:
                    item.rmdir()
                except OSError:
                    pass
        except OSError:
            failed.append(str(item))
    return removed, reclaimed, failed


def _dir_stats(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    total = 0
    count = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
            count += 1
    return total, count


def _backups_dir(root: Path = ROOT) -> Path:
    d = root / "private-data" / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _db_env_and_url() -> tuple[dict[str, str], str, str, str, str]:
    engine = get_engine()
    url = engine.url
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    host = str(url.host or "127.0.0.1")
    port = str(url.port or 5432)
    user = str(url.username or "postgres")
    dbname = str(url.database or "classpulse")
    return env, host, port, user, dbname


def storage_overview(root: Path = ROOT) -> dict[str, Any]:
    engine = get_engine()
    with Session(engine) as db:
        db_size = int(db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
        obs_count = int(db.scalar(select(func.count(Observation.id))) or 0)
        sess_count = int(db.scalar(select(func.count(AnalysisSession.id))) or 0)
        running_count = int(
            db.scalar(select(func.count(AnalysisSession.id)).where(AnalysisSession.lifecycle_status == "RUNNING")) or 0
        )
        out_count = int(db.scalar(select(func.count(AnalysisOutput.id))) or 0)
        rec_count = int(db.scalar(select(func.count(Recording.id))) or 0)
        exc_count = int(db.scalar(select(func.count(ExceptionReport.id))) or 0)
        tables = [
            {
                "table": str(r[0]),
                "live_rows": int(r[1]),
                "dead_rows": int(r[2]),
                "total_bytes": int(r[3]),
            }
            for r in db.execute(
                text(
                    "SELECT relname, n_live_tup, n_dead_tup, pg_total_relation_size(relid) "
                    "FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 12"
                )
            ).fetchall()
        ]

    du = shutil.disk_usage(root)
    try:
        import psutil
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        ram_total = int(vm.total)
        ram_avail = int(vm.available)
        swap_used = int(sw.used)
    except Exception:
        ram_total = ram_avail = swap_used = 0
    rec_bytes, rec_files = _dir_stats(root / "private-data" / "recordings")
    out_bytes, out_files = _dir_stats(root / "private-data" / "outputs")
    tmp_bytes, tmp_files = _dir_stats(root / "private-data" / "runtime" / "tmp")
    bkp_bytes, bkp_files = _dir_stats(_backups_dir(root))
    ext_bytes, ext_files = _dir_stats(root / "private-data" / "external-testing")
    src_bytes, src_files = _dir_stats(root / "private-data" / "sources")
    proc_bytes, proc_files = _dir_stats(root / "private-data" / "processed")
    audit_bytes, audit_files = _dir_stats(root / "private-data" / "audits")
    models_bytes, models_files = _dir_stats(root / "artifacts" / "models")
    warnings = []
    if du.free < 2 * 1024 * 1024 * 1024:
        warnings.append("Available disk space is below 2 GiB.")
    backups = list_backups(root)
    return {
        "database_size_bytes": db_size,
        "disk_free_bytes": du.free,
        "disk_total_bytes": du.total,
        "host_resources": {
            "disk_total_bytes": du.total,
            "disk_used_bytes": du.used,
            "disk_free_bytes": du.free,
            "ram_total_bytes": ram_total,
            "ram_available_bytes": ram_avail,
            "swap_used_bytes": swap_used,
        },
        "counts": {
            "observations": obs_count,
            "sessions": sess_count,
            "running_sessions": running_count,
            "outputs": out_count,
            "recordings": rec_count,
            "exception_reports": exc_count,
        },
        "storage": {
            "recordings_bytes": rec_bytes,
            "recordings_files": rec_files,
            "outputs_bytes": out_bytes,
            "outputs_files": out_files,
            "temp_bytes": tmp_bytes,
            "temp_files": tmp_files,
            "backups_bytes": bkp_bytes,
            "backups_files": bkp_files,
            "external_testing_bytes": ext_bytes,
            "external_testing_files": ext_files,
            "sources_bytes": src_bytes,
            "sources_files": src_files,
            "processed_bytes": proc_bytes,
            "processed_files": proc_files,
            "audits_bytes": audit_bytes,
            "audits_files": audit_files,
            "models_bytes": models_bytes,
            "models_files": models_files,
            "reclaimable_operational_bytes": rec_bytes + out_bytes + tmp_bytes,
        },
        "tables": tables,
        "last_backup": backups[0] if backups else None,
        "warnings": warnings,
    }


def list_backups(root: Path = ROOT) -> list[dict[str, Any]]:
    bdir = _backups_dir(root)
    out = []
    for meta_path in sorted(bdir.glob("*.meta.json"), reverse=True):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            dump_path = bdir / meta.get("filename", "")
            meta["exists"] = dump_path.is_file()
            out.append(meta)
        except Exception:
            continue
    return out


def create_backup(root: Path = ROOT, *, actor_id: str | None = None) -> dict[str, Any]:
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump binary is not installed or not on PATH.")
    du = shutil.disk_usage(root)
    if du.free < 512 * 1024 * 1024:
        raise RuntimeError("Insufficient disk space (< 512 MiB free) to create backup safely.")

    env, host, port, user, dbname = _db_env_and_url()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    fname = f"classpulse_{dbname}_{stamp}.dump"
    bdir = _backups_dir(root)
    dump_path = bdir / fname
    cmd = [
        pg_dump,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "-h", host,
        "-p", port,
        "-U", user,
        "-f", str(dump_path),
        dbname,
    ]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if res.returncode != 0 or not dump_path.is_file():
        dump_path.unlink(missing_ok=True)
        raise RuntimeError("Database backup failed. Check local database permissions and storage.")

    h = hashlib.sha256()
    with dump_path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    sha = h.hexdigest()

    # Verify archive readability via pg_restore --list
    pg_restore = shutil.which("pg_restore")
    verified_readable = False
    if pg_restore:
        chk = subprocess.run([pg_restore, "--list", str(dump_path)], env=env, capture_output=True, text=True, timeout=30)
        verified_readable = chk.returncode == 0

    meta = {
        "filename": fname,
        "database": dbname,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "size_bytes": dump_path.stat().st_size,
        "sha256": sha,
        "verified_readable": verified_readable,
        "actor_id": actor_id,
    }
    (bdir / f"{fname}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def verify_backup_restore(filename: str, target_db: str, root: Path = ROOT) -> dict[str, Any]:
    """Verify backup checksum and restore into an isolated target database."""
    if not re.fullmatch(r"[a-zA-Z0-9_]+_test", target_db):
        raise ValueError("Restore verification requires a disposable database whose name ends with _test.")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("Invalid backup filename.")
    bdir = _backups_dir(root)
    dump_path = (bdir / filename).resolve()
    if dump_path.parent != bdir.resolve() or not dump_path.is_file():
        raise FileNotFoundError("Backup file not found.")
    meta_path = bdir / f"{filename}.meta.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        h = hashlib.sha256()
        with dump_path.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        if h.hexdigest() != meta.get("sha256"):
            raise ValueError("Backup SHA-256 checksum mismatch.")

    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("pg_restore binary not found.")
    env, host, port, user, _dbname = _db_env_and_url()
    cmd = [pg_restore, "--single-transaction", "--clean", "--if-exists", "--no-owner", "--no-privileges",
           "-h", host, "-p", port, "-U", user, "-d", target_db, str(dump_path)]
    res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    return {"restored": res.returncode == 0, "target_db": target_db, "stderr": res.stderr.strip()[:500]}


def cleanup_temp_files(root: Path = ROOT, *, dry_run: bool = True, actor_id: str | None = None) -> dict[str, Any]:
    tmp_dir = root / "private-data" / "runtime" / "tmp"
    files = [f for f in tmp_dir.rglob("*") if f.is_file()] if tmp_dir.exists() else []
    reclaimable = sum(f.stat().st_size for f in files)
    removed = 0
    if not dry_run:
        for f in files:
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
        if actor_id is not None:
            from .auth import record_audit
            record_audit("temporary_files_cleaned", "success", actor_admin_id=actor_id,
                         resource_type="storage", detail={"removed": removed})
    return {"dry_run": dry_run, "files_affected": len(files), "removed": removed, "reclaimable_bytes": reclaimable}


def preview_selective_reset(scopes: list[str], root: Path = ROOT) -> dict[str, Any]:
    selected = set(scopes or [])
    invalid = selected - ALLOWED_SCOPES
    if invalid:
        raise ValueError(f"Unsupported reset scope(s): {sorted(invalid)}")
    engine = get_engine()
    with Session(engine) as db:
        running = int(db.scalar(select(func.count(AnalysisSession.id)).where(
            AnalysisSession.lifecycle_status.in_(("RUNNING", "FINALIZING")))) or 0)
        counts: dict[str, int] = {}
        if "observations" in selected or "completed_sessions" in selected:
            counts["observations"] = int(db.scalar(select(func.count(Observation.id))) or 0)
        if "completed_sessions" in selected:
            counts["completed_sessions"] = int(
                db.scalar(select(func.count(AnalysisSession.id)).where(AnalysisSession.lifecycle_status != "RUNNING")) or 0
            )
        if "reports" in selected or "completed_sessions" in selected:
            counts["analysis_outputs"] = int(db.scalar(select(func.count(AnalysisOutput.id))) or 0)
            counts["exception_reports"] = int(db.scalar(select(func.count(ExceptionReport.id))) or 0)
        if "recordings" in selected:
            counts["recordings"] = int(db.scalar(select(func.count(Recording.id))) or 0)
    reclaimable = 0
    if "temp_files" in selected:
        reclaimable += _dir_stats(root / "private-data" / "runtime" / "tmp")[0]
    if "reports" in selected:
        reclaimable += _dir_stats(root / "private-data" / "outputs")[0]
    if "recordings" in selected:
        reclaimable += _dir_stats(root / "private-data" / "recordings" / "uploads")[0]
    return {
        "scopes": sorted(selected),
        "running_sessions": running,
        "blocked": running > 0,
        "estimated_rows": counts,
        "estimated_reclaimable_bytes": reclaimable,
        "preserved": ["admin_users", "classrooms", "timetable_schedules", "lecture_occurrences", "security_audit_logs", "model_weights"],
    }


def execute_selective_reset(scopes: list[str], *, actor_id: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    if not _RESET_LOCK.acquire(blocking=False):
        raise RuntimeError("Another reset operation is already in progress.")
    try:
        prev = preview_selective_reset(scopes, root=root)
        if prev["blocked"]:
            raise RuntimeError("Cannot execute reset while an analysis or report is in progress.")
        selected = set(prev["scopes"])
        engine = get_engine()
        deleted_rows: dict[str, int] = {}
        with Session(engine) as db, db.begin():
            if "observations" in selected or "completed_sessions" in selected:
                deleted_rows["observations"] = db.connection().execute(delete(Observation)).rowcount
            if "reports" in selected or "completed_sessions" in selected:
                deleted_rows["analysis_outputs"] = db.connection().execute(delete(AnalysisOutput)).rowcount
                deleted_rows["exception_reports"] = db.connection().execute(delete(ExceptionReport)).rowcount
            if "completed_sessions" in selected:
                deleted_rows["lecture_events"] = db.connection().execute(delete(LectureEvent)).rowcount
                deleted_rows["analysis_sessions"] = (
                    db.connection().execute(delete(AnalysisSession).where(AnalysisSession.lifecycle_status != "RUNNING")).rowcount
                )
            if "recordings" in selected:
                deleted_rows["recordings"] = db.connection().execute(delete(Recording)).rowcount
            db.add(
                SecurityAuditLog(
                    actor_admin_id=actor_id,
                    action="selective_data_reset",
                    outcome="success",
                    detail_json={"scopes": sorted(selected), "deleted_rows": deleted_rows},
                )
            )
        deleted_files = 0
        reclaimed_bytes = 0
        failed_paths: list[str] = []
        if "temp_files" in selected:
            r_cnt, r_bytes, r_fail = _safe_delete_children(root / "private-data" / "runtime" / "tmp", root / "private-data")
            deleted_files += r_cnt
            reclaimed_bytes += r_bytes
            failed_paths.extend(r_fail)
        if "reports" in selected or "completed_sessions" in selected:
            r_cnt, r_bytes, r_fail = _safe_delete_children(root / "private-data" / "outputs", root / "private-data")
            deleted_files += r_cnt
            reclaimed_bytes += r_bytes
            failed_paths.extend(r_fail)
        if "recordings" in selected:
            r_cnt, r_bytes, r_fail = _safe_delete_children(root / "private-data" / "recordings" / "uploads", root / "private-data")
            deleted_files += r_cnt
            reclaimed_bytes += r_bytes
            failed_paths.extend(r_fail)
        return {
            "status": "partial" if failed_paths else "completed",
            "deleted_rows": deleted_rows,
            "deleted_files": deleted_files,
            "reclaimed_bytes": reclaimed_bytes,
            "failed_file_count": len(failed_paths),
            "preserved": prev["preserved"],
        }
    finally:
        _RESET_LOCK.release()


def clear_all_analysis_data(confirmation: str, *, actor_id: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    """Delete operational analysis data (uploads, outputs, reports, sessions) while preserving config & models."""
    if confirmation != "CLEAR ALL ANALYSIS DATA":
        raise ValueError("Confirmation phrase must match 'CLEAR ALL ANALYSIS DATA'.")
    return execute_selective_reset(
        ["temp_files", "observations", "reports", "completed_sessions", "recordings"],
        actor_id=actor_id,
        root=root,
    )


def execute_factory_reset(confirmation: str, *, actor_id: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    if confirmation != "RESET CLASSPULSE DATA":
        raise ValueError("Confirmation phrase must match 'RESET CLASSPULSE DATA'.")
    if not _RESET_LOCK.acquire(blocking=False):
        raise RuntimeError("Another reset operation is already in progress.")
    try:
        engine = get_engine()
        with Session(engine) as db:
            running = int(db.scalar(select(func.count(AnalysisSession.id)).where(
                AnalysisSession.lifecycle_status.in_(("RUNNING", "FINALIZING")))) or 0)
            if running > 0:
                raise RuntimeError("Cannot run factory reset while an analysis or report is in progress.")
        backup = create_backup(root, actor_id=actor_id)
        deleted_rows: dict[str, int] = {}
        with Session(engine) as db, db.begin():
            for name, model in [
                ("observations", Observation),
                ("analysis_outputs", AnalysisOutput),
                ("exception_reports", ExceptionReport),
                ("lecture_events", LectureEvent),
                ("analysis_sessions", AnalysisSession),
                ("recordings", Recording),
            ]:
                deleted_rows[name] = db.connection().execute(delete(model)).rowcount
            db.add(
                SecurityAuditLog(
                    actor_admin_id=actor_id,
                    action="factory_data_reset",
                    outcome="success",
                    detail_json={"backup": backup["filename"], "deleted_rows": deleted_rows},
                )
            )
        cleanup_temp_files(root, dry_run=False)
        return {"status": "completed", "backup": backup, "deleted_rows": deleted_rows}
    finally:
        _RESET_LOCK.release()


def retention_cleanup(
    *,
    observation_days: int = 30,
    artifact_days: int = 90,
    dry_run: bool = True,
    actor_id: str | None = None,
    root: Path = ROOT,
    audit_preview: bool = False,
) -> dict[str, Any]:
    """Prune archived raw rows with a verified CSV and stale temporary outputs."""
    from datetime import timedelta
    if observation_days < 1 or artifact_days < 1:
        raise ValueError("Retention days must be >= 1.")
    now = datetime.now(timezone.utc)
    obs_cutoff = now - timedelta(days=observation_days)
    art_cutoff = now - timedelta(days=artifact_days)

    if not _RESET_LOCK.acquire(blocking=False):
        raise RuntimeError("Another storage maintenance operation is active.")
    try:
        engine = get_engine()
        with Session(engine) as db, db.begin():
            query = select(AnalysisSession).where(
                AnalysisSession.lifecycle_status == "COMPLETED",
                AnalysisSession.created_at < max(obs_cutoff, art_cutoff),
            )
            if not dry_run:
                query = query.with_for_update(skip_locked=True)
            eligible_sids = []
            temp_outputs: list[tuple[str, Path, int]] = []
            for row in db.scalars(query):
                snapshot = row.snapshot or {}
                if snapshot.get("evaluation_identity") or not snapshot.get("report_validation"):
                    continue
                identifier = snapshot["session_id"]
                try:
                    folder = output_folder(root, identifier)
                except ValueError as exc:
                    log_failure(str(row.id), "retention_path", exc)
                    continue
                if row.created_at < obs_cutoff and artifact_verified(folder, "observations.csv", snapshot):
                    eligible_sids.append(row.id)
                if row.created_at < art_cutoff:
                    for path in folder.glob(".*.tmp-*"):
                        if not path.is_symlink() and path.is_file():
                            size = path.stat().st_size
                            temp_outputs.append((identifier, path, size))
            obs_rows = int(db.scalar(select(func.count(Observation.id)).where(
                Observation.analysis_session_id.in_(eligible_sids))) or 0) if eligible_sids else 0
            removed_obs = removed_files = failed_files = 0
            if not dry_run:
                if eligible_sids:
                    removed_obs = db.connection().execute(delete(Observation).where(
                        Observation.analysis_session_id.in_(eligible_sids))).rowcount
                for identifier, path, _ in temp_outputs:
                    try:
                        path.unlink(missing_ok=True)
                        removed_files += 1
                    except OSError as exc:
                        failed_files += 1
                        log_failure(identifier, "retention_cleanup", exc)
                db.add(SecurityAuditLog(
                    actor_admin_id=actor_id, action="retention_cleanup",
                    outcome="partial" if failed_files else "success",
                    detail_json={"observation_days": observation_days, "artifact_days": artifact_days,
                                 "removed_observations": removed_obs, "removed_artifact_files": removed_files,
                                 "failed_artifact_files": failed_files},
                ))
            elif audit_preview:
                db.add(SecurityAuditLog(
                    actor_admin_id=actor_id, action="retention_cleanup", outcome="preview",
                    detail_json={"observation_days": observation_days, "artifact_days": artifact_days,
                                 "estimated_observation_rows": obs_rows, "estimated_artifact_files": len(temp_outputs)},
                ))

        return {
            "dry_run": dry_run, "observation_days": observation_days, "artifact_days": artifact_days,
            "eligible_observation_sessions": len(eligible_sids), "estimated_observation_rows": obs_rows,
            "removed_observations": removed_obs,
            "eligible_artifact_sessions": len({identifier for identifier, _, _ in temp_outputs}),
            "estimated_artifact_files": len(temp_outputs),
            "estimated_reclaimable_bytes": sum(size for _, _, size in temp_outputs),
            "removed_artifact_files": removed_files, "failed_artifact_files": failed_files,
        }
    finally:
        _RESET_LOCK.release()

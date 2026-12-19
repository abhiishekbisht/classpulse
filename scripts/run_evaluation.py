#!/usr/bin/env python3
"""Single-command launcher for ClassPulse AI Competition Evaluation Mode."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ensure_eval_db(db_name: str) -> None:
    """Create isolated evaluation database if missing and apply Alembic migrations."""
    import psycopg
    from psycopg import sql
    host = os.environ.get("CLASSPULSE_DB_HOST", "127.0.0.1")
    port = os.environ.get("CLASSPULSE_DB_PORT", "5432")
    user = os.environ.get("CLASSPULSE_DB_USER", os.environ.get("USER", "postgres"))
    password = os.environ.get("CLASSPULSE_DB_PASSWORD", "")
    with psycopg.connect(host=host, port=port, user=user, password=password, dbname="postgres", autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
            print(f"[eval] Created isolated evaluation database: {db_name}")
        app_user = os.environ.get("CLASSPULSE_DB_USER", "classpulse_app")
        try:
            conn.execute(sql.SQL("ALTER DATABASE {} OWNER TO {}").format(sql.Identifier(db_name), sql.Identifier(app_user)))
        except psycopg.errors.InsufficientPrivilege:
            print(f"[eval] Verify that {app_user} already has access to the evaluation database.", file=sys.stderr)
    with psycopg.connect(host=host, port=port, user=user, password=password, dbname=db_name, autocommit=True) as dconn:
        try:
            dconn.execute(sql.SQL("GRANT ALL ON SCHEMA public TO {}").format(sql.Identifier(app_user)))
        except psycopg.errors.InsufficientPrivilege:
            print(f"[eval] Verify that {app_user} already has schema privileges.", file=sys.stderr)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=str(ROOT), check=True)


def main() -> None:
    os.environ.setdefault("CLASSPULSE_ENV", "development")
    os.environ["CLASSPULSE_EVALUATION_MODE"] = "1"
    os.environ["CLASSPULSE_DEMO_MODE"] = "0"
    os.environ.setdefault("CLASSPULSE_DEV_HTTP_COOKIES", "1")
    eval_db = os.environ.setdefault("CLASSPULSE_DB_NAME", "classpulse_eval")

    # 1. Validate dependencies
    for mod in ("fastapi", "uvicorn", "cv2", "ultralytics", "reportlab", "sqlalchemy", "psycopg"):
        try:
            __import__(mod)
        except ImportError as exc:
            raise SystemExit(f"Missing required dependency '{mod}': {exc}")

    # 2. Validate required model weights
    for weight in ("artifacts/models/trained/teacher_yolo11n_E02.pt", "artifacts/models/yolo11n.pt"):
        if not (ROOT / weight).is_file():
            raise SystemExit(f"Missing required model weights: {ROOT / weight}")

    # 3. Ensure isolated evaluation DB & migrations
    _ensure_eval_db(eval_db)

    # 4. Idempotently seed evaluation accounts
    from classpulse.auth import seed_evaluation_accounts
    seed_evaluation_accounts()

    print("\n============================================================")
    print("  ClassPulse AI — Evaluation Mode Ready")
    print("  URL:         http://127.0.0.1:8000/login")
    print(f"  Database:    {eval_db} (isolated)")
    print("  Admin:       admin / admin123")
    print("  Super Admin: superadmin / superadmin123")
    print("============================================================\n")

    os.execv(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "classpulse.server:app", "--host", "127.0.0.1", "--port", "8000"],
    )


if __name__ == "__main__":
    main()

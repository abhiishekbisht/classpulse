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
    host = os.environ.get("CLASSPULSE_DB_HOST", "127.0.0.1")
    port = os.environ.get("CLASSPULSE_DB_PORT", "5432")
    user = os.environ.get("CLASSPULSE_DB_USER", os.environ.get("USER", "postgres"))
    password = os.environ.get("CLASSPULSE_DB_PASSWORD", "")
    conninfo = f"host={host} port={port} user={user} dbname=postgres" + (f" password={password}" if password else "")
    with psycopg.connect(conninfo, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{db_name}"')
            print(f"[eval] Created isolated evaluation database: {db_name}")
        app_user = os.environ.get("CLASSPULSE_DB_USER", "classpulse_app")
        try:
            conn.execute(f'ALTER DATABASE "{db_name}" OWNER TO "{app_user}"')
        except Exception:
            pass
    db_conninfo = f"host={host} port={port} user={user} dbname={db_name}" + (f" password={password}" if password else "")
    with psycopg.connect(db_conninfo, autocommit=True) as dconn:
        try:
            dconn.execute(f'GRANT ALL ON SCHEMA public TO "{os.environ.get("CLASSPULSE_DB_USER", "classpulse_app")}"')
        except Exception:
            pass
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

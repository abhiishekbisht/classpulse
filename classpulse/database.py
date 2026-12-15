"""PostgreSQL connection and declarative schema for ClassPulse Studio."""
from __future__ import annotations

from contextlib import contextmanager
import os
import sys
from pathlib import Path
from typing import Iterator
from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]


def _load_env() -> None:
    path = ROOT / ".env"
    if not path.is_file():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env()


def database_url() -> str:
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        url = explicit.replace("postgresql://", "postgresql+psycopg://", 1)
        if not url.startswith("postgresql+psycopg://"):
            raise RuntimeError("DATABASE_URL must use PostgreSQL with the Psycopg 3 driver.")
        result = url
    else:
        user = quote_plus(os.environ.get("CLASSPULSE_DB_USER", "classpulse_app"))
        password = quote_plus(os.environ.get("CLASSPULSE_DB_PASSWORD", ""))
        host = os.environ.get("CLASSPULSE_DB_HOST", "127.0.0.1")
        port = os.environ.get("CLASSPULSE_DB_PORT", "5432")
        name = os.environ.get("CLASSPULSE_DB_NAME", "classpulse")
        if not password:
            raise RuntimeError("PostgreSQL password is missing; set CLASSPULSE_DB_PASSWORD in the project .env file.")
        result = f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"
    testing = os.environ.get("CLASSPULSE_ENV") == "test" or "pytest" in sys.argv[0] or "unittest" in sys.argv[0]
    if testing:
        from sqlalchemy.engine import make_url
        database_name = make_url(result).database or ""
        if not database_name.endswith("_test"):
            raise RuntimeError("Tests must use a separate PostgreSQL database whose name ends with _test; the application database is protected.")
    return result


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
SessionLocal = None


def get_engine() -> Engine:
    global _engine, SessionLocal
    if _engine is None:
        try:
            _engine = create_engine(database_url(), pool_pre_ping=True, pool_size=5, max_overflow=5)
        except Exception as exc:
            raise RuntimeError(f"ClassPulse PostgreSQL configuration error: {exc}") from exc
        SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


@contextmanager
def session_scope() -> Iterator[Session]:
    get_engine()
    assert SessionLocal is not None
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def db_error(exc: Exception) -> str:
    return ("Cannot connect to the ClassPulse PostgreSQL database. Start the local PostgreSQL service, "
            "verify the classpulse database and classpulse_app role, and check DATABASE_URL in .env. "
            f"Details: {exc}")

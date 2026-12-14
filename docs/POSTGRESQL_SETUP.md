# Local PostgreSQL Setup

The application uses a local PostgreSQL service, SQLAlchemy 2.x, Psycopg 3, Pydantic, and Alembic. The service must listen on loopback only. Do not expose it on a public interface.

## macOS with Homebrew

The current local setup uses PostgreSQL 17:

```sh
brew install postgresql@17
brew services start postgresql@17
```

The default Homebrew cluster listens on `localhost`. Verify it with:

```sh
/opt/homebrew/opt/postgresql@17/bin/psql -d postgres -c 'SHOW listen_addresses'
```

Create the dedicated least-privilege role and database once. Choose a unique password and do not commit it:

```sql
CREATE ROLE classpulse_app LOGIN PASSWORD 'replace-with-a-unique-local-password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE DATABASE classpulse OWNER classpulse_app;
```

Copy `.env.example` to `.env`, set the same password, and keep `.env` private and ignored by Git. The provided project setup uses `127.0.0.1:5432` and database `classpulse`. The application role owns only the dedicated application database and is not a superuser.

## Install, migrate, and run

```sh
.venv/bin/python -m pip install -r requirements-ml.txt
.venv/bin/alembic upgrade head
.venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Alembic is the only schema-change path. A fresh migration creates `recordings`, `analysis_sessions`, `observations`, and `analysis_outputs`. It does not import or copy SQLite records.

## QA database safety

Create a separate database owned by the same local application role, for example `classpulse_test`. Run test migrations with `CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_test`. The database layer refuses test-mode connections unless the database name ends with `_test`. Do not run destructive setup against `classpulse`.

## Connection failures

The server does not initialize SQLite as a fallback. Startup and health checks explain that PostgreSQL must be started and that the database, role, and `.env` connection values must be checked. Migrations must be applied before starting the application.

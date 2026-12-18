"""Transactional, append-only local report revisions and durable session history."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from .reporting import build_official_report_fields


SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS revisions (
        id TEXT,
        revision INTEGER,
        session TEXT,
        data TEXT,
        PRIMARY KEY(id, revision)
    )""",
    """CREATE TABLE IF NOT EXISTS events (
        session TEXT,
        key TEXT,
        revision INTEGER,
        processed REAL,
        data TEXT,
        PRIMARY KEY(session, key, revision)
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        lecture_id TEXT,
        source_id TEXT,
        source_mode TEXT,
        room TEXT,
        classroom_id TEXT,
        teacher TEXT,
        subject TEXT,
        scheduled_date TEXT,
        period TEXT,
        scheduled_start TEXT,
        scheduled_end TEXT,
        lifecycle TEXT NOT NULL,
        start_status TEXT,
        end_status TEXT,
        criterion TEXT,
        presence_ratio REAL,
        duration REAL,
        elapsed REAL,
        error TEXT,
        created_at_utc TEXT NOT NULL,
        updated_at_utc TEXT NOT NULL,
        snapshot_json TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS evidence_frames (
        evidence_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        report_id TEXT NOT NULL,
        report_revision INTEGER NOT NULL,
        recording_id TEXT,
        source_mode TEXT,
        frame_role TEXT NOT NULL,
        event_type TEXT NOT NULL,
        source_timestamp REAL NOT NULL,
        source_pts_seconds REAL,
        frame_index INTEGER,
        captured_at_utc TEXT NOT NULL,
        expires_at_utc TEXT,
        content_type TEXT NOT NULL,
        byte_size INTEGER NOT NULL,
        content_sha256 TEXT NOT NULL,
        file_relpath TEXT NOT NULL,
        data_json TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_revisions_session ON revisions(session, id, revision)",
    "CREATE INDEX IF NOT EXISTS idx_events_session ON events(session)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at_utc DESC)",
    "CREATE INDEX IF NOT EXISTS idx_evidence_session ON evidence_frames(session_id, report_id)",
)


class Ledger:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._initialized = False

    def ensure_schema(self, db: sqlite3.Connection) -> None:
        if self._initialized:
            return
        for stmt in SCHEMA_SQL:
            db.execute(stmt)
        self._initialized = True

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                self.ensure_schema(db)
                yield db

    @contextmanager
    def read(self):
        """Open a read-only SQLite view without acquiring a write transaction."""
        if not self.path.exists():
            yield None
            return
        uri = f"file:{self.path.resolve().as_posix()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
            db.execute("PRAGMA query_only = ON")
            yield db

    @staticmethod
    def _table_exists(db: sqlite3.Connection, name: str) -> bool:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())

    @staticmethod
    def latest(db, key):
        row = db.execute("SELECT data FROM revisions WHERE id=? ORDER BY revision DESC LIMIT 1", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def append(db, record):
        # Older local revisions stored the session key in lecture_id.
        record.setdefault("session_id", record.get("lecture_id"))
        record["published_at_utc"] = datetime.now(timezone.utc).isoformat()
        record["revision"] += 1
        record["official_fields"] = build_official_report_fields(record)
        db.execute(
            "INSERT INTO revisions VALUES(?,?,?,?)",
            (record["report_id"], record["revision"], record["session_id"], json.dumps(record, allow_nan=False)),
        )

    def sync(self, session, reports, *, lecture_id=None, source_mode="unknown", context=None):
        result = []
        with self.transaction() as db:
            for report in reports:
                kind = report["type"]
                suffix = str(report["event_at"]) if kind == "Early End Report" else ""
                key = f"{session}:{kind}:{suffix}"
                record = self.latest(db, key) or dict(
                    report_id=key,
                    session_id=session,
                    lecture_id=lecture_id or session,
                    source_mode=source_mode,
                    revision=0,
                    review_status="pending",
                    reviewer_note="",
                    evidence=[],
                    context=context or {},
                )
                target_context = context if context is not None else record.get("context", {})
                if (
                    report != record.get("report")
                    or record.get("lecture_id") != (lecture_id or session)
                    or record.get("source_mode") != source_mode
                    or (context is not None and record.get("context") != target_context)
                ):
                    if record["revision"]:
                        older = db.execute(
                            "SELECT data FROM revisions WHERE id=? AND revision<?",
                            (key, record["revision"]),
                        )
                        if any(
                            (parsed := json.loads(row[0]))["report"] == report
                            and parsed.get("context", {}) == target_context
                            for row in older
                        ):
                            result.append(record)
                            continue
                    record.update(
                        session_id=session,
                        lecture_id=lecture_id or session,
                        source_mode=source_mode,
                        report=report,
                        context=target_context,
                        review_status="pending",
                    )
                    self.append(db, record)
                elif "official_fields" not in record:
                    record["official_fields"] = build_official_report_fields(record)
                result.append(record)
        return result

    def amend(self, key, **changes):
        with self.transaction() as db:
            record = self.latest(db, key)
            if record is None:
                raise KeyError(key)
            if "attachment" in changes:
                attachment = changes.pop("attachment")
                items = record["evidence"]
                if not any(item["evidence_id"] == attachment["evidence_id"] for item in items):
                    changes["evidence"] = [*items, attachment]
            if any(record.get(k) != v for k, v in changes.items()):
                record.update(changes)
                self.append(db, record)
            return record

    def attach_evidence(self, key: str, attachment: dict) -> dict:
        """Attach an evidence frame to the latest revision without resetting review state."""
        with self.transaction() as db:
            record = self.latest(db, key)
            if record is None:
                raise KeyError(key)
            items = list(record.get("evidence", []))
            if not any(item.get("evidence_id") == attachment.get("evidence_id") for item in items):
                items.append(attachment)
                record["evidence"] = items
                self.append(db, record)
            return record

    def save_evidence(self, record: dict) -> dict:
        with self.transaction() as db:
            db.execute(
                """INSERT OR REPLACE INTO evidence_frames (
                    evidence_id, session_id, report_id, report_revision, recording_id,
                    source_mode, frame_role, event_type, source_timestamp, source_pts_seconds,
                    frame_index, captured_at_utc, expires_at_utc, content_type, byte_size,
                    content_sha256, file_relpath, data_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record["evidence_id"],
                    record["session_id"],
                    record["report_id"],
                    int(record["report_revision"]),
                    record.get("recording_id"),
                    record.get("source_mode"),
                    record["frame_role"],
                    record["event_type"],
                    float(record["source_timestamp"]),
                    record.get("source_pts_seconds"),
                    record.get("frame_index"),
                    record["captured_at_utc"],
                    record.get("expires_at_utc"),
                    record["content_type"],
                    int(record["byte_size"]),
                    record["content_sha256"],
                    record["file_relpath"],
                    json.dumps(record, allow_nan=False),
                ),
            )
            return record

    def get_evidence(self, evidence_id: str) -> dict | None:
        with self.read() as db:
            if db is None or not self._table_exists(db, "evidence_frames"):
                return None
            row = db.execute("SELECT data_json FROM evidence_frames WHERE evidence_id=?", (evidence_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def session_evidence(self, session_id: str) -> list[dict]:
        with self.read() as db:
            if db is None or not self._table_exists(db, "evidence_frames"):
                return []
            rows = db.execute(
                "SELECT data_json FROM evidence_frames WHERE session_id=? ORDER BY source_timestamp ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            return [json.loads(row[0]) for row in rows]

    def current(self, session):
        with self.read() as db:
            if db is None or not self._table_exists(db, "revisions"):
                return []
            rows = db.execute(
                """SELECT r.data FROM revisions r
                JOIN (SELECT id, MAX(revision) AS revision FROM revisions
                      WHERE session=? GROUP BY id) latest USING(id,revision)
                ORDER BY r.rowid""",
                (session,),
            ).fetchall()
            items = []
            for row in rows:
                parsed = json.loads(row[0])
                parsed.setdefault("official_fields", build_official_report_fields(parsed))
                items.append(parsed)
            return items

    def history(self, key):
        with self.read() as db:
            if db is None or not self._table_exists(db, "revisions"):
                return []
            rows = db.execute("SELECT data FROM revisions WHERE id=? ORDER BY revision", (key,)).fetchall()
            items = []
            for row in rows:
                parsed = json.loads(row[0])
                parsed.setdefault("official_fields", build_official_report_fields(parsed))
                items.append(parsed)
            return items

    def event(self, session, key, kind, observed, confirmed, reference, provenance, expected=0):
        """Append only against the caller's known revision. Identical retries are safe."""
        import time

        if not 0 <= observed <= confirmed:
            raise ValueError("Invalid event times")
        payload = dict(
            event_id=f"{session}:{key}",
            session_id=session,
            event_type=kind,
            source_timestamp=observed,
            confirmation_timestamp=confirmed,
            evidence=reference,
            provenance=provenance,
            review_status="pending",
        )
        encoded = json.dumps(payload, sort_keys=True, allow_nan=False)
        with self.transaction() as db:
            prev = db.execute(
                "SELECT revision,data FROM events WHERE session=? AND key=? ORDER BY revision DESC LIMIT 1",
                (session, key),
            ).fetchone()
            revision = prev[0] if prev else 0
            if prev and prev[1] == encoded:
                return revision
            if revision != expected:
                raise ValueError("Stale event revision")
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (session, key, revision + 1, time.time(), encoded))
            return revision + 1

    def events(self, session):
        with self.read() as db:
            if db is None or not self._table_exists(db, "events"):
                return []
            rows = db.execute("SELECT revision,processed,data FROM events WHERE session=? ORDER BY rowid", (session,)).fetchall()
            return [dict(json.loads(data), revision=rev, processing_timestamp=when) for rev, when, data in rows]

    def save_session(self, snapshot: dict) -> None:
        session_id = snapshot.get("session_id")
        if not session_id:
            return
        now = datetime.now(timezone.utc).isoformat()
        occurrence = snapshot.get("occurrence")
        occ: dict = occurrence if isinstance(occurrence, dict) else {}
        encoded = json.dumps(snapshot, allow_nan=False)
        with self.transaction() as db:
            existing = db.execute("SELECT created_at_utc FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            created_at = existing[0] if existing else now
            db.execute(
                """INSERT OR REPLACE INTO sessions (
                    session_id, lecture_id, source_id, source_mode, room, classroom_id,
                    teacher, subject, scheduled_date, period, scheduled_start, scheduled_end,
                    lifecycle, start_status, end_status, criterion, presence_ratio, duration,
                    elapsed, error, created_at_utc, updated_at_utc, snapshot_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    session_id,
                    snapshot.get("lecture_id") or session_id,
                    snapshot.get("source_id") or occ.get("source"),
                    snapshot.get("source_mode"),
                    snapshot.get("room") or occ.get("room"),
                    snapshot.get("classroom_id") or occ.get("classroom_id"),
                    snapshot.get("teacher") or occ.get("teacher"),
                    snapshot.get("subject") or occ.get("subject"),
                    occ.get("date") or snapshot.get("date"),
                    occ.get("period") or snapshot.get("period"),
                    snapshot.get("scheduled_start") or occ.get("start"),
                    snapshot.get("scheduled_end") or occ.get("end"),
                    snapshot.get("lifecycle", "UNKNOWN"),
                    snapshot.get("start_status"),
                    snapshot.get("end_status"),
                    snapshot.get("criterion"),
                    snapshot.get("presence_ratio"),
                    snapshot.get("duration"),
                    snapshot.get("elapsed"),
                    snapshot.get("error"),
                    created_at,
                    now,
                    encoded,
                ),
            )

    def get_session(self, session_id: str) -> dict | None:
        with self.read() as db:
            if db is None or not self._table_exists(db, "sessions"):
                return None
            row = db.execute("SELECT snapshot_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def list_sessions(self, limit: int = 100) -> list[dict]:
        with self.read() as db:
            if db is None:
                return []
            items: list[dict] = []
            seen: set[str] = set()
            has_revisions = self._table_exists(db, "revisions")
            has_events = self._table_exists(db, "events")
            has_evidence = self._table_exists(db, "evidence_frames")
            if self._table_exists(db, "sessions"):
                rows = db.execute(
                    """SELECT session_id, lecture_id, source_id, source_mode, room, classroom_id,
                              teacher, subject, scheduled_date, period, scheduled_start, scheduled_end,
                              lifecycle, start_status, end_status, criterion, presence_ratio, duration,
                              elapsed, error, created_at_utc, updated_at_utc
                       FROM sessions ORDER BY updated_at_utc DESC, rowid DESC LIMIT ?""",
                    (limit,),
                ).fetchall()
                for r in rows:
                    sid = r[0]
                    seen.add(sid)
                    report_count = (
                        db.execute("SELECT COUNT(DISTINCT id) FROM revisions WHERE session=?", (sid,)).fetchone()[0]
                        if has_revisions
                        else 0
                    )
                    event_count = (
                        db.execute("SELECT COUNT(*) FROM events WHERE session=?", (sid,)).fetchone()[0]
                        if has_events
                        else 0
                    )
                    evidence_count = (
                        db.execute("SELECT COUNT(*) FROM evidence_frames WHERE session_id=?", (sid,)).fetchone()[0]
                        if has_evidence
                        else 0
                    )
                    items.append(
                        {
                            "session": sid,
                            "session_id": sid,
                            "reports": report_count,
                            "report_count": report_count,
                            "event_count": event_count,
                            "evidence_count": evidence_count,
                            "lecture_id": r[1],
                            "source_id": r[2],
                            "source_mode": r[3],
                            "room": r[4],
                            "classroom_id": r[5],
                            "teacher": r[6],
                            "subject": r[7],
                            "date": r[8],
                            "period": r[9],
                            "scheduled_start": r[10],
                            "scheduled_end": r[11],
                            "lifecycle": r[12],
                            "start_status": r[13],
                            "end_status": r[14],
                            "criterion": r[15],
                            "presence_ratio": r[16],
                            "duration": r[17],
                            "elapsed": r[18],
                            "error": r[19],
                            "created_at_utc": r[20],
                            "updated_at_utc": r[21],
                        }
                    )
            if has_revisions and len(items) < limit:
                legacy_rows = db.execute(
                    "SELECT session, COUNT(DISTINCT id) FROM revisions GROUP BY session ORDER BY MAX(rowid) DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                for sid, count in legacy_rows:
                    if sid in seen:
                        continue
                    items.append(
                        {
                            "session": sid,
                            "session_id": sid,
                            "reports": count,
                            "report_count": count,
                            "event_count": 0,
                            "evidence_count": 0,
                            "lifecycle": "LEGACY_REPORTS_ONLY",
                        }
                    )
                    if len(items) >= limit:
                        break
            return items

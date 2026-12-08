"""Transactional, append-only local report revisions."""
import json
import sqlite3
from datetime import datetime, timezone
from contextlib import closing, contextmanager
from pathlib import Path


class Ledger:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS revisions (id TEXT, revision INTEGER, session TEXT, data TEXT, PRIMARY KEY(id, revision))")
            db.execute("BEGIN IMMEDIATE")
            yield db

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
        db.execute("INSERT INTO revisions VALUES(?,?,?,?)", (record["report_id"], record["revision"],
                   record["session_id"], json.dumps(record, allow_nan=False)))

    def sync(self, session, reports, *, lecture_id=None, source_mode="unknown"):
        result = []
        with self.transaction() as db:
            for report in reports:
                kind = report["type"]
                suffix = str(report["event_at"]) if kind == "Early End Report" else ""
                key = f"{session}:{kind}:{suffix}"
                record = self.latest(db, key) or dict(report_id=key, session_id=session,
                      lecture_id=lecture_id or session, source_mode=source_mode, revision=0,
                      review_status="pending", reviewer_note="", evidence=[])
                if (report != record.get("report") or record.get("lecture_id") != (lecture_id or session)
                        or record.get("source_mode") != source_mode):
                    if record["revision"]:
                        older = db.execute("SELECT data FROM revisions WHERE id=? AND revision<?",
                                           (key,record["revision"]))
                        if any(json.loads(row[0])["report"] == report for row in older):
                            result.append(record)
                            continue
                    record.update(session_id=session, lecture_id=lecture_id or session,
                                  source_mode=source_mode, report=report, review_status="pending")
                    self.append(db, record)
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

    def current(self, session):
        with self.transaction() as db:
            rows = db.execute("""SELECT r.data FROM revisions r
                JOIN (SELECT id, MAX(revision) AS revision FROM revisions
                      WHERE session=? GROUP BY id) latest USING(id,revision)
                ORDER BY r.rowid""", (session,))
            return [json.loads(row[0]) for row in rows]

    def history(self, key):
        with self.transaction() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT data FROM revisions WHERE id=? ORDER BY revision", (key,))]

    def event(self, session, key, kind, observed, confirmed, reference, provenance, expected=0):
        """Append only against the caller's known revision. Identical retries are safe."""
        import time
        if not 0 <= observed <= confirmed:
            raise ValueError("Invalid event times")
        payload = dict(event_id=f'{session}:{key}',session_id=session,event_type=kind,
                       source_timestamp=observed,confirmation_timestamp=confirmed,
                       evidence=reference,provenance=provenance,review_status="pending")
        encoded = json.dumps(payload,sort_keys=True,allow_nan=False)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS events
                (session TEXT,key TEXT,revision INTEGER,processed REAL,data TEXT,PRIMARY KEY(session,key,revision))""")
            prev = db.execute("SELECT revision,data FROM events WHERE session=? AND key=? ORDER BY revision DESC LIMIT 1",(session,key)).fetchone()
            revision = prev[0] if prev else 0
            if prev and prev[1]==encoded:
                return revision
            if revision != expected:
                raise ValueError("Stale event revision")
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)",(session,key,revision+1,time.time(),encoded))
            return revision+1

    def events(self, session):
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'").fetchone():
                return []
            rows = db.execute("SELECT revision,processed,data FROM events WHERE session=? ORDER BY rowid",(session,))
            return [dict(json.loads(data),revision=rev,processing_timestamp=when) for rev,when,data in rows]

"""Immutable dated occurrences and the current local timetable."""
import json
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def bounds(row):
    try:
        zone = ZoneInfo(row["timezone"])
    except (KeyError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Choose a valid IANA timezone for the occurrence.") from exc

    def instant(clock):
        wall = datetime.fromisoformat(f"{row['date']}T{clock}")
        local = wall.replace(tzinfo=zone)
        utc = local.astimezone(timezone.utc)
        if (utc.astimezone(zone).replace(tzinfo=None) != wall
                or local.replace(fold=1).utcoffset() != local.utcoffset()):
            raise ValueError("Choose an unambiguous local class time.")
        return utc

    return instant(row["start"]), instant(row["end"])


def scheduled_duration(row):
    if row.get("date"):
        start, end = bounds(row)
    else:
        start, end = (datetime.strptime(row[k], "%H:%M") for k in ("start", "end"))
    return (end - start).total_seconds()


def recording_window(row, source):
    if not row or not all(row.get(k) for k in ("date", "timezone", "period", "lecture_id", "teacher", "room")):
        raise ValueError("Choose a dated lecture occurrence with a timezone, period, room and teacher.")
    if row.get("source") != source or row.get("monitoring_mode") != "recorded_neural":
        raise ValueError("This occurrence must be assigned to the selected recording ID.")
    offset = row.get("capture_offset_seconds")
    if offset is None or not math.isfinite(offset):
        raise ValueError("Set capture_offset_seconds explicitly (clip start minus scheduled start).")
    duration = scheduled_duration(row)
    if duration <= 0 or offset >= duration:
        raise ValueError("The recording starts outside the scheduled window.")
    return duration, offset


def timetable_rows(root):
    runtime = root / "private-data/runtime"
    database = runtime / "occurrences.sqlite3"
    if database.exists():
        with closing(sqlite3.connect(database)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schedule'").fetchone():
                return [json.loads(row[0]) for row in db.execute("SELECT data FROM schedule ORDER BY position")]
    legacy = runtime / "timetable.json"
    return json.loads(legacy.read_text()) if legacy.exists() else []


def get_occurrence(root, ident):
    for row in timetable_rows(root):
        if row.get("lecture_id") == ident:
            return row
    raise ValueError("Occurrence is no longer scheduled. Refresh the timetable.")


def _canonical_occurrence(row):
    normalized = dict(row)
    offset = normalized.get("capture_offset_seconds")
    if isinstance(offset, (int, float)) and not isinstance(offset, bool):
        normalized["capture_offset_seconds"] = float(offset)
    return json.dumps(normalized, sort_keys=True, allow_nan=False)


def save_rows(root, rows):
    runtime = root / "private-data/runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(runtime / "occurrences.sqlite3")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS occurrences (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS schedule (position INTEGER PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("DELETE FROM schedule")
        for position, row in enumerate(rows):
            data = json.dumps(row, sort_keys=True, allow_nan=False)
            key = row["lecture_id"]
            prior = db.execute("SELECT data FROM occurrences WHERE id=?", (key,)).fetchone()
            if prior and _canonical_occurrence(json.loads(prior[0])) != _canonical_occurrence(row):
                raise ValueError("A dated occurrence is immutable. Assign a new lecture_id for a correction.")
            if row.get("date") and not prior:
                db.execute("INSERT INTO occurrences VALUES (?,?)", (key, data))
            db.execute("INSERT INTO schedule VALUES (?,?)", (position, data))

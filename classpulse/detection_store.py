"""Timestamp-indexed, disk-backed detection history for bounded-memory seeking."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any


SCHEMA = """
CREATE TABLE IF NOT EXISTS session_detections (
    session_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    elapsed REAL NOT NULL,
    source_video_seconds REAL,
    frame_width INTEGER,
    frame_height INTEGER,
    teacher_present TEXT NOT NULL,
    confidence REAL,
    confidence_percent REAL,
    confidence_color TEXT NOT NULL,
    candidate_count INTEGER NOT NULL,
    role_confirmed INTEGER NOT NULL,
    observation_state TEXT NOT NULL,
    camera_health TEXT NOT NULL,
    detections_json TEXT NOT NULL,
    PRIMARY KEY (session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_session_det_video_ts
    ON session_detections(session_id, source_video_seconds, elapsed);
CREATE INDEX IF NOT EXISTS idx_session_det_elapsed
    ON session_detections(session_id, elapsed);
"""


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "seq": row["seq"],
        "elapsed": row["elapsed"],
        "source_video_seconds": row["source_video_seconds"],
        "frame_width": row["frame_width"],
        "frame_height": row["frame_height"],
        "teacher_present": row["teacher_present"],
        "confidence": row["confidence"],
        "confidence_percent": row["confidence_percent"],
        "confidence_color": row["confidence_color"],
        "candidate_count": row["candidate_count"],
        "role_confirmed": bool(row["role_confirmed"]),
        "observation_state": row["observation_state"],
        "camera_health": row["camera_health"],
        "detections": json.loads(row["detections_json"]),
    }


class DetectionStore:
    """SQLite WAL store indexing sampled per-frame detections without RAM growth."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._write_db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _write_db(self):
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def _read_db(self):
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        try:
            yield conn
        finally:
            conn.close()

    def append_batch(self, session_id: str, rows: list[dict[str, Any]]) -> None:
        """Persist a batch of sampled frame records idempotently by (session_id, seq)."""
        if not rows:
            return
        params = [
            (
                session_id,
                int(item["seq"]),
                float(item["elapsed"]),
                float(item["source_video_seconds"]) if item.get("source_video_seconds") is not None else None,
                int(item["frame_width"]) if item.get("frame_width") is not None else None,
                int(item["frame_height"]) if item.get("frame_height") is not None else None,
                str(item["teacher_present"]),
                float(item["confidence"]) if item.get("confidence") is not None else None,
                float(item["confidence_percent"]) if item.get("confidence_percent") is not None else None,
                str(item["confidence_color"]),
                int(item.get("candidate_count", 0)),
                int(bool(item.get("role_confirmed"))),
                str(item["observation_state"]),
                str(item["camera_health"]),
                json.dumps(item.get("detections") or [], sort_keys=True, allow_nan=False),
            )
            for item in rows
        ]
        with self._write_db() as db:
            db.executemany(
                """INSERT OR REPLACE INTO session_detections
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                params,
            )

    def count(self, session_id: str) -> int:
        with self._read_db() as db:
            row = db.execute(
                "SELECT COUNT(*) AS cnt FROM session_detections WHERE session_id=?",
                (session_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def query_nearest(
        self,
        session_id: str,
        target_seconds: float,
        *,
        tolerance: float = 0.75,
        by: str = "source_video_seconds",
    ) -> dict[str, Any] | None:
        """Return nearest healthy sampled frame within tolerance, else None to avoid stale boxes."""
        if by not in {"source_video_seconds", "elapsed"}:
            raise ValueError("by must be source_video_seconds or elapsed")
        col = by
        with self._read_db() as db:
            row = db.execute(
                f"""SELECT * FROM session_detections
                    WHERE session_id=?
                      AND {col} IS NOT NULL
                      AND ABS({col} - ?) <= ?
                    ORDER BY ABS({col} - ?) ASC, seq DESC
                    LIMIT 1""",
                (session_id, float(target_seconds), float(tolerance), float(target_seconds)),
            ).fetchone()
            return _row_to_dict(row) if row is not None else None

    def query_window(
        self,
        session_id: str,
        *,
        start: float = 0.0,
        end: float | None = None,
        limit: int = 200,
        by: str = "source_video_seconds",
    ) -> list[dict[str, Any]]:
        if by not in {"source_video_seconds", "elapsed"}:
            raise ValueError("by must be source_video_seconds or elapsed")
        limit = max(1, min(int(limit), 1000))
        col = by
        clauses = ["session_id=?", f"{col} IS NOT NULL", f"{col} >= ?"]
        params: list[Any] = [session_id, float(start)]
        if end is not None:
            clauses.append(f"{col} <= ?")
            params.append(float(end))
        params.append(limit)
        sql = f"SELECT * FROM session_detections WHERE {' AND '.join(clauses)} ORDER BY {col} ASC, seq ASC LIMIT ?"
        with self._read_db() as db:
            rows = db.execute(sql, params).fetchall()
            return [_row_to_dict(row) for row in rows]

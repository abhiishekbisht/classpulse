"""Bounded-batch observation access backed by PostgreSQL."""
from pathlib import Path
from typing import Any

from .repositories import StudioRepository


class DetectionStore:
    """Compatibility-shaped adapter over the Studio observations repository."""

    def __init__(self, _unused_path: Path | None = None) -> None:
        self.repository = StudioRepository()

    def append_batch(self, session_id: str, rows: list[dict[str, Any]]) -> None:
        self.repository.append_observations(session_id, rows)

    def count(self, session_id: str) -> int:
        return self.repository.observation_count(session_id)

    def query_nearest(self, session_id: str, target_seconds: float, *, tolerance: float = .75,
                      by: str = "source_video_seconds") -> dict[str, Any] | None:
        rows = self.repository.observations(session_id, target=target_seconds,
                                            tolerance=tolerance) if by == "source_video_seconds" else self.repository.observations(
                                                session_id, target=target_seconds, tolerance=tolerance)
        return rows[0] if rows else None

    def query_window(self, session_id: str, *, start: float = 0.0, end: float | None = None,
                     limit: int = 200, by: str = "source_video_seconds") -> list[dict[str, Any]]:
        return self.repository.observations(session_id, start=start, end=end, limit=limit, source_clock=by == "source_video_seconds")

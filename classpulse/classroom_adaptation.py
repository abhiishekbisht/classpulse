"""Automated provisional classroom context adaptation from video observations.

Derives non-binding contextual priors (persistent seating cells, instructional
regions, movement corridors, and repeated entrance/exit edge trajectories)
without manual calibration or assuming the teacher occupies one fixed spot.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .calibration import Point


@dataclass
class _CellStats:
    total_hits: int = 0
    compact_hits: int = 0
    upright_hits: int = 0
    transition_hits: int = 0


class ClassroomContextAdapter:
    """Derives provisional classroom spatial priors on a bounded 10x10 grid."""

    def __init__(self, *, rows: int = 10, cols: int = 10, min_observations: int = 30) -> None:
        if rows < 2 or cols < 2 or min_observations < 1:
            raise ValueError("Invalid grid dimensions or min_observations")
        self.rows = rows
        self.cols = cols
        self.min_observations = min_observations
        self._cells: dict[tuple[int, int], _CellStats] = {}
        self._last_cell: dict[str, tuple[int, int]] = {}
        self._entry_edges: dict[str, int] = {"left": 0, "right": 0, "top": 0, "bottom": 0}
        self._exit_edges: dict[str, int] = {"left": 0, "right": 0, "top": 0, "bottom": 0}
        self._total_observations = 0

    def _cell(self, point: Point) -> tuple[int, int]:
        cx = min(self.cols - 1, max(0, int(point[0] * self.cols)))
        cy = min(self.rows - 1, max(0, int(point[1] * self.rows)))
        return (cy, cx)

    @staticmethod
    def _edge_label(point: Point, margin: float = 0.08) -> str | None:
        x, y = point
        if x <= margin:
            return "left"
        if x >= 1.0 - margin:
            return "right"
        if y <= margin:
            return "top"
        if y >= 1.0 - margin:
            return "bottom"
        return None

    def observe(
        self,
        track_id: str,
        box: tuple[float, float, float, float],
        width: int,
        height: int,
        *,
        is_new_track: bool = False,
    ) -> None:
        if width <= 0 or height <= 0:
            return
        x1, y1, x2, y2 = map(float, box)
        bw = max(1e-3, x2 - x1)
        bh = max(1e-3, y2 - y1)
        aspect = bh / bw
        foot = (min(1.0, max(0.0, (x1 + x2) / (2.0 * width))), min(1.0, max(0.0, y2 / height)))
        cell = self._cell(foot)
        stats = self._cells.setdefault(cell, _CellStats())
        stats.total_hits += 1
        if aspect <= 1.35:
            stats.compact_hits += 1
        elif aspect >= 1.55:
            stats.upright_hits += 1

        prev = self._last_cell.get(track_id)
        if prev is not None and prev != cell:
            stats.transition_hits += 1
        self._last_cell[track_id] = cell
        self._total_observations += 1

        if is_new_track:
            edge = self._edge_label(foot)
            if edge:
                self._entry_edges[edge] += 1

    def record_track_retired(self, track_id: str, last_box: tuple[float, float, float, float], width: int, height: int) -> None:
        self._last_cell.pop(track_id, None)
        if width <= 0 or height <= 0:
            return
        x1, _, x2, y2 = map(float, last_box)
        foot = (min(1.0, max(0.0, (x1 + x2) / (2.0 * width))), min(1.0, max(0.0, y2 / height)))
        edge = self._edge_label(foot)
        if edge:
            self._exit_edges[edge] += 1

    def derive_priors(self) -> dict[str, Any]:
        if self._total_observations < self.min_observations or not self._cells:
            return {
                "available": False,
                "provisional": True,
                "reason": "insufficient_observations",
                "total_observations": self._total_observations,
                "seating_cells": [],
                "instructional_cells": [],
                "movement_corridor_cells": [],
                "entry_edges": dict(self._entry_edges),
                "exit_edges": dict(self._exit_edges),
            }

        seating: list[list[int]] = []
        instructional: list[list[int]] = []
        corridors: list[list[int]] = []
        min_cell_hits = max(3, self._total_observations // 50)
        for (r, c), st in sorted(self._cells.items()):
            if st.total_hits < min_cell_hits:
                continue
            compact_ratio = st.compact_hits / st.total_hits
            upright_ratio = st.upright_hits / st.total_hits
            trans_ratio = st.transition_hits / st.total_hits
            if compact_ratio >= 0.55 and trans_ratio < 0.25:
                seating.append([r, c])
            elif upright_ratio >= 0.45 and compact_ratio < 0.45:
                instructional.append([r, c])
            if trans_ratio >= 0.25 and st.transition_hits >= 2:
                corridors.append([r, c])

        return {
            "available": True,
            "provisional": True,
            "total_observations": self._total_observations,
            "seating_cells": seating,
            "instructional_cells": instructional,
            "movement_corridor_cells": corridors,
            "entry_edges": dict(self._entry_edges),
            "exit_edges": dict(self._exit_edges),
        }

    def prior_hint(self, footpoint: Point) -> float:
        """Return a bounded [0.0, 0.5] provisional contextual prior for footpoint."""
        if self._total_observations < self.min_observations:
            return 0.0
        cell = self._cell(footpoint)
        st = self._cells.get(cell)
        if st is None or st.total_hits < 3:
            return 0.0
        upright_ratio = st.upright_hits / st.total_hits
        compact_ratio = st.compact_hits / st.total_hits
        trans_ratio = st.transition_hits / st.total_hits
        if upright_ratio >= 0.45 and compact_ratio < 0.45:
            return 0.35 if trans_ratio >= 0.25 else 0.25
        if trans_ratio >= 0.30:
            return 0.20
        return 0.0

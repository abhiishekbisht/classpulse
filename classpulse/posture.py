"""Optional lightweight posture and gesture cues for hybrid teacher-role analysis.

Uses bounding-box aspect/elevation dynamics or optional pose keypoints without
requiring external model downloads. Outputs are uncalibrated experimental cues.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Sequence

from .tracking import Box


@dataclass(frozen=True)
class PostureEstimate:
    aspect_ratio: float
    standing_cue: float
    upper_body_activity: float
    posture_label: str
    posture_hint: float
    method: str = "geometry_heuristic"
    calibrated_probability: bool = False


class PostureEstimator:
    """Estimate upright posture and upper-body gesture cues from boxes or keypoints."""

    def __init__(self, *, history_size: int = 8) -> None:
        if history_size < 2:
            raise ValueError("history_size must be at least 2")
        self.history_size = history_size
        self._boxes: dict[str, deque[tuple[float, Box]]] = {}

    def reset(self, track_id: str | None = None) -> None:
        if track_id is None:
            self._boxes.clear()
        else:
            self._boxes.pop(track_id, None)

    def estimate(
        self,
        track_id: str,
        timestamp: float,
        box: Box,
        frame_width: int,
        frame_height: int,
        *,
        keypoints: Sequence[Sequence[float]] | None = None,
    ) -> PostureEstimate:
        x1, y1, x2, y2 = box
        w = max(1e-3, float(x2) - float(x1))
        h = max(1e-3, float(y2) - float(y1))
        aspect = h / w

        hist = self._boxes.setdefault(track_id, deque(maxlen=self.history_size))
        hist.append((float(timestamp), box))

        if keypoints is not None and len(keypoints) >= 13:
            standing, gesture = self._from_keypoints(keypoints)
            method = "pose_keypoints"
        else:
            # Upright standing person typically shows taller aspect (>1.5) vs seated (~0.9-1.3).
            standing = max(0.0, min(1.0, (aspect - 1.05) / 1.15))
            gesture = self._width_variance_activity(hist)
            method = "geometry_heuristic"

        # Upper-half vertical placement: head/shoulders higher in frame are common while standing.
        top_norm = max(0.0, min(1.0, 1.0 - (float(y1) / max(1, frame_height))))
        hint = max(0.0, min(1.0, 0.55 * standing + 0.30 * gesture + 0.15 * top_norm))
        if gesture >= 0.45 and standing >= 0.45:
            label = "active_gesture"
        elif standing >= 0.55:
            label = "standing"
        elif standing <= 0.30:
            label = "seated_or_compact"
        else:
            label = "ambiguous_posture"

        return PostureEstimate(
            aspect_ratio=round(aspect, 3),
            standing_cue=round(standing, 4),
            upper_body_activity=round(gesture, 4),
            posture_label=label,
            posture_hint=round(hint, 4),
            method=method,
            calibrated_probability=False,
        )

    @staticmethod
    def _width_variance_activity(hist: deque[tuple[float, Box]]) -> float:
        if len(hist) < 2:
            return 0.0
        widths = [max(1.0, b[2] - b[0]) for _, b in hist]
        centers_x = [(b[0] + b[2]) / 2.0 for _, b in hist]
        mean_w = sum(widths) / len(widths)
        w_spread = max(widths) - min(widths)
        dx = max(centers_x) - min(centers_x)
        rel_motion = (w_spread + 0.5 * dx) / max(1.0, mean_w)
        return max(0.0, min(1.0, rel_motion / 0.45))

    @staticmethod
    def _from_keypoints(keypoints: Sequence[Sequence[float]]) -> tuple[float, float]:
        # COCO 17-keypoint indices: 5/6 shoulders, 9/10 wrists, 11/12 hips, 15/16 ankles.
        def _pt(idx: int) -> tuple[float, float, float] | None:
            if idx >= len(keypoints) or len(keypoints[idx]) < 2:
                return None
            kp = keypoints[idx]
            conf = float(kp[2]) if len(kp) >= 3 else 1.0
            return (float(kp[0]), float(kp[1]), conf) if conf >= 0.25 else None

        shoulders = [p for p in (_pt(5), _pt(6)) if p is not None]
        hips = [p for p in (_pt(11), _pt(12)) if p is not None]
        wrists = [p for p in (_pt(9), _pt(10)) if p is not None]
        ankles = [p for p in (_pt(15), _pt(16)) if p is not None]
        if not shoulders or not hips:
            return 0.5, 0.0
        sh_y = sum(p[1] for p in shoulders) / len(shoulders)
        hip_y = sum(p[1] for p in hips) / len(hips)
        torso_h = max(1.0, abs(hip_y - sh_y))
        if ankles:
            ank_y = sum(p[1] for p in ankles) / len(ankles)
            full_ratio = max(0.0, (ank_y - sh_y) / torso_h)
            standing = max(0.0, min(1.0, (full_ratio - 1.5) / 1.3))
        else:
            standing = 0.6
        gesture = 0.0
        if wrists:
            # Raised or extended wrists relative to shoulders indicate board/lectern gestures.
            raise_scores = [max(0.0, min(1.0, (hip_y - w[1]) / (1.3 * torso_h))) for w in wrists]
            gesture = max(raise_scores)
        return standing, gesture

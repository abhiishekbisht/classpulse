"""Anonymous, session-local physical person tracks with bounded recovery."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from collections import deque
from itertools import groupby
from math import hypot, isfinite
from typing import Any, Iterable, Protocol

Box = tuple[float, float, float, float]
MIN_ROLE_CONFIDENCE = 0.4


@dataclass(frozen=True)
class TrackingConfig:
    """Validated time-aware safeguards shared by the session tracker and role resolver."""
    association_iou: float = .35
    high_confidence_threshold: float = .449
    low_confidence_threshold: float = .10
    new_track_threshold: float = .10
    confirmation_observations: int = 3
    lost_track_retention_seconds: float = 8.0
    occlusion_tolerance_seconds: float = 2.0
    motion_consistency_per_second: float = 1.5
    reassociation_ambiguity_margin: float = .10
    source_observation_freshness_seconds: float = 8.0
    interruption_gap_seconds: float = 2.5
    max_track_history: int = 256
    max_active_tracks: int = 256
    allow_track_recovery: bool = False

    def __post_init__(self) -> None:
        thresholds = (self.high_confidence_threshold, self.low_confidence_threshold,
                      self.new_track_threshold, self.reassociation_ambiguity_margin,
                      self.association_iou)
        if (any(not isfinite(value) or not 0 <= value <= 1 for value in thresholds)
                or self.low_confidence_threshold > self.high_confidence_threshold
                or self.new_track_threshold < self.low_confidence_threshold
                or self.confirmation_observations < 1
                or any(not isfinite(value) or value <= 0 for value in (
                    self.lost_track_retention_seconds, self.occlusion_tolerance_seconds,
                    self.motion_consistency_per_second, self.source_observation_freshness_seconds,
                    self.interruption_gap_seconds))
                or self.max_track_history < 1 or self.max_active_tracks < 1):
            raise ValueError("Invalid tracking configuration")


@dataclass(frozen=True)
class Detection:
    timestamp: float
    box: Box
    confidence: float
    backend_track_id: int | str | None = None
    role: str = "teacher_candidate"
    ambiguous: bool = False
    role_eligible: bool = True
    person_confidence: float | None = None
    person_box: Box | None = None
    teacher_box: Box | None = None
    backend_epoch: int = 0

    @property
    def teacher_confidence(self) -> float | None:
        return self.confidence if self.role == "teacher_candidate" else None

    @property
    def tracking_confidence(self) -> float:
        if self.person_confidence is not None:
            return self.person_confidence
        # Legacy callers may supply the person score in the positional field.
        return self.confidence


@dataclass(frozen=True)
class TrackObservation:
    timestamp: float
    box: Box
    confidence: float
    recovered: bool = False
    person_confidence: float | None = None
    person_box: Box | None = None
    teacher_box: Box | None = None
    teacher_confidence: float | None = None
    role_eligible: bool = False
    association_score: float | None = None


@dataclass
class AnonymousTrack:
    track_id: str
    first_seen: float
    last_seen: float
    observations: deque[TrackObservation] = field(default_factory=lambda: deque(maxlen=256))
    backend_ids: set[int | str] = field(default_factory=set)
    backend_epoch: int = 0

    parent_id: str | None = None
    transition: str = "new"
    ambiguous: bool = False
    handoff_velocity: tuple[float, float] | None = None
    config: TrackingConfig = field(default_factory=TrackingConfig, repr=False)

    def __post_init__(self) -> None:
        if self.observations.maxlen != self.config.max_track_history:
            self.observations = deque(self.observations, maxlen=self.config.max_track_history)

    def observe(self, detection: Detection, *, association_score: float | None = None) -> None:
        self.last_seen = detection.timestamp
        self.observations.append(TrackObservation(
            detection.timestamp, detection.box, detection.teacher_confidence or 0.0,
            recovered=self.transition == "recovered",
            person_confidence=detection.person_confidence,
            person_box=detection.person_box,
            teacher_box=detection.teacher_box,
            teacher_confidence=detection.teacher_confidence,
            role_eligible=detection.teacher_confidence is not None and detection.role_eligible,
            association_score=association_score,
        ))
        if detection.backend_track_id is not None:
            self.backend_ids = {detection.backend_track_id}
            self.backend_epoch = detection.backend_epoch


class TrackerBackend(Protocol):
    def update(self, detections: Iterable[Detection]) -> Iterable[Detection]: ...


class ByteTrackAdapter:
    """Thin optional bridge around an injected ByteTrack-compatible backend."""
    def __init__(self, backend: TrackerBackend) -> None:
        self.backend = backend

    @classmethod
    def from_optional_package(cls, **kwargs: Any) -> "ByteTrackAdapter":
        """Create an adapter only when a compatible optional package is installed."""
        try:
            from boxmot import ByteTrack  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("Optional ByteTrack integration requires boxmot; install it separately") from exc
        return cls(ByteTrack(**kwargs))

    def update(self, detections: Iterable[Detection]) -> list[Detection]:
        return list(self.backend.update(detections))


class _ByteTrackBoxes:
    """Minimal sliceable container matching Ultralytics BYTETracker input contract."""

    def __init__(self, xywh, conf, cls) -> None:
        self.xywh = xywh
        self.conf = conf
        self.cls = cls

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, mask):
        return _ByteTrackBoxes(self.xywh[mask], self.conf[mask], self.cls[mask])


class UltralyticsByteTrackAdapter:
    """Real ByteTrack multi-object tracker backed by ultralytics.trackers.BYTETracker."""

    def __init__(
        self,
        *,
        track_high_thresh: float = 0.449,
        track_low_thresh: float = 0.10,
        new_track_thresh: float = 0.25,
        track_buffer: int = 30,
        track_buffer_seconds: float | None = None,
        frame_rate: float = 30.0,
        match_thresh: float = 0.85,
        fuse_score: bool = True,
    ) -> None:
        from types import SimpleNamespace
        from ultralytics.trackers.byte_tracker import BYTETracker

        effective_fps = max(1.0, float(frame_rate))
        effective_buffer = (
            max(2, int(round(float(track_buffer_seconds) * effective_fps)))
            if track_buffer_seconds is not None
            else int(track_buffer)
        )
        args = SimpleNamespace(
            track_high_thresh=float(track_high_thresh),
            track_low_thresh=float(track_low_thresh),
            new_track_thresh=float(new_track_thresh),
            track_buffer=effective_buffer,
            match_thresh=float(match_thresh),
            fuse_score=bool(fuse_score),
        )
        self._tracker = BYTETracker(args)
        self.epoch = 0

    def reset(self) -> None:
        self._tracker.reset()
        self.epoch += 1

    def update(self, detections: Iterable[Detection], *, image=None) -> list[Detection]:
        import numpy as np

        rows = [replace(d, backend_epoch=self.epoch) for d in detections]
        if not rows:
            empty = _ByteTrackBoxes(
                np.zeros((0, 4), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
            )
            self._tracker.update(empty, img=image)
            return []

        xywh = np.array(
            [
                [
                    (box[0] + box[2]) / 2.0,
                    (box[1] + box[3]) / 2.0,
                    max(1.0, box[2] - box[0]),
                    max(1.0, box[3] - box[1]),
                ]
                for box in (d.person_box or d.box for d in rows)
            ],
            dtype=np.float32,
        )
        conf = np.array([d.tracking_confidence for d in rows], dtype=np.float32)
        cls = np.zeros(len(rows), dtype=np.float32)
        tracked = self._tracker.update(_ByteTrackBoxes(xywh, conf, cls), img=image)
        if tracked is None or len(tracked) == 0:
            return rows

        for row in tracked:
            # ByteTrack uses physical-person inputs. Keep the original observation and confidence.
            src_idx = int(row[7]) if len(row) >= 8 else -1
            if 0 <= src_idx < len(rows):
                rows[src_idx] = replace(rows[src_idx], backend_track_id=f"bt-{int(row[4])}")
        return rows


def deduplicate_detections(detections: Iterable[Detection], iou_threshold: float = 0.45) -> list[Detection]:
    """Suppress overlapping same-frame candidate boxes, keeping the highest confidence."""
    ordered = sorted(detections, key=lambda d: d.confidence, reverse=True)
    kept: list[Detection] = []
    for det in ordered:
        if any(intersection_over_union(det.box, k.box) >= iou_threshold for k in kept):
            continue
        kept.append(det)
    return kept


def intersection_over_union(a: Box, b: Box) -> float:
    ax1, ay1, ax2, ay2 = a; bx1, by1, bx2, by2 = b
    iw = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    ih = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    area_a = max(0.0, ax2-ax1) * max(0.0, ay2-ay1)
    area_b = max(0.0, bx2-bx1) * max(0.0, by2-by1)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def maximum_weight_one_to_one(weights: list[list[float]]) -> dict[int, int]:
    """Deterministic rectangular Hungarian assignment; zero-weight dummy columns permit misses."""
    rows = len(weights)
    if not rows:
        return {}
    cols = max((len(row) for row in weights), default=0)
    cols = max(cols, rows)
    matrix = [list(row) + [0.0] * (cols - len(row)) for row in weights]
    # Hungarian algorithm for minimum cost, applied to negative association scores.
    u, v = [0.0] * (rows + 1), [0.0] * (cols + 1)
    p, way = [0] * (cols + 1), [0] * (cols + 1)
    for i in range(1, rows + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (cols + 1)
        used = [False] * (cols + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta, j1 = float("inf"), 0
            for j in range(1, cols + 1):
                if used[j]:
                    continue
                cur = -matrix[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j], way[j] = cur, j0
                if minv[j] < delta:
                    delta, j1 = minv[j], j
            for j in range(cols + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    return {p[j] - 1: j - 1 for j in range(1, cols + 1) if p[j] and
            j - 1 < len(weights[p[j] - 1]) and weights[p[j] - 1][j - 1] > 0}


class TrackManager:
    """Associate current physical observations with bounded, ephemeral identities."""
    def __init__(self, *, config: TrackingConfig | None = None,
                 recovery_seconds: float | None = None, iou_threshold: float | None = None) -> None:
        selected = config or TrackingConfig()
        if recovery_seconds is not None or iou_threshold is not None:
            selected = replace(selected,
                lost_track_retention_seconds=(selected.lost_track_retention_seconds if recovery_seconds is None else recovery_seconds),
                association_iou=(selected.association_iou if iou_threshold is None else iou_threshold))
        self.config = selected
        self.recovery_seconds = selected.lost_track_retention_seconds
        self.iou_threshold = selected.association_iou
        self._next_id = 1
        self._last_timestamp = -1.0
        self._last_occupied = -1.0
        self._last_count = 0
        self.tracks: dict[str, AnonymousTrack] = {}

    @staticmethod
    def _motion(track: AnonymousTrack, detection: Detection) -> tuple[float, bool]:
        """Score compatible geometry and identify a well supported moving trajectory."""
        last = track.observations[-1]
        score = TrackManager._box_motion(track, detection.timestamp, last.box, detection.box)
        if score[0] >= track.config.association_iou:
            return score
        if last.teacher_box is not None and detection.teacher_box is not None:
            return TrackManager._box_motion(track, detection.timestamp, last.teacher_box, detection.teacher_box,
                                            teacher_geometry=True)
        return score

    @staticmethod
    def _box_motion(track, now, box, new, *, teacher_geometry=False):
        last = track.observations[-1]
        w, h = box[2]-box[0], box[3]-box[1]
        nw, nh = new[2]-new[0], new[3]-new[1]
        dt = now - last.timestamp
        overlap = intersection_over_union(box, new)
        intersection = overlap * (w*h + nw*nh) / (1 + overlap)
        containment = intersection / min(w*h, nw*nh)
        # Upper- and full-body detections can alternate at the same head-height
        # anchor. Only use this edge with strong actual overlap and a fresh sample.
        upper_body_match = (
            track.config.allow_track_recovery and 0 < dt <= track.config.occlusion_tolerance_seconds
            and overlap >= .30 and containment >= .85
            and abs(box[1] - new[1]) <= .15 * min(h, nh)
            and abs((box[0]+box[2]) - (new[0]+new[2])) <= .50 * min(w, nw)
        )
        anchor = .80 * containment if upper_body_match else 0.0
        if dt <= 0 or not (.45 <= nw/w <= 2.22 and .45 <= nh/h <= 2.22):
            return anchor, False
        dx = ((new[0]+new[2])-(box[0]+box[2]))/(2*w)
        dy = ((new[1]+new[3])-(box[1]+box[3]))/(2*h)
        if hypot(dx, dy) > .18 + track.config.motion_consistency_per_second * dt:
            return anchor, False
        if len(track.observations) < 2:
            return max(overlap, anchor), False
        prior = track.observations[-2]
        earlier = prior.teacher_box if teacher_geometry else prior.box
        step = last.timestamp - prior.timestamp
        if earlier is None or step <= 0 or step > track.config.occlusion_tolerance_seconds:
            return max(overlap, anchor), False
        vx = ((box[0]+box[2])-(earlier[0]+earlier[2]))/(2*w*step)
        vy = ((box[1]+box[3])-(earlier[1]+earlier[3]))/(2*h*step)
        residual = hypot(dx-vx*dt, dy-vy*dt)
        if residual > .55:
            return max(.80 * overlap if overlap >= .55 else 0.0, anchor), False
        shift_x, shift_y = vx*dt*w, vy*dt*h
        predicted = (box[0]+shift_x, box[1]+shift_y, box[2]+shift_x, box[3]+shift_y)
        predicted_overlap = intersection_over_union(predicted, new)
        # Use motion to distinguish close candidates, including across a short missed frame.
        aligned = dx*vx+dy*vy > 0 and hypot(dx, dy) >= .04
        overlap_support = .82 * overlap if aligned or hypot(vx, vy) <= .45 else 0.0
        score = max(.25 * overlap + .75 * predicted_overlap, overlap_support, anchor if overlap < .75 else 0)
        return score, aligned and residual <= .10 and dt <= track.config.occlusion_tolerance_seconds

    @staticmethod
    def motion(track: AnonymousTrack, detection: Detection) -> tuple[bool, bool]:
        score, moving = TrackManager._motion(track, detection)
        return score >= track.config.association_iou, moving

    def update(self, detections: Iterable[Detection], *, timestamp: float | None = None,
               occluded_primary: str | None = None) -> list[AnonymousTrack]:
        rows = list(detections)
        if timestamp is not None and any(d.timestamp != timestamp for d in rows):
            raise ValueError("Detections must match the frame clock")
        groups = [(timestamp, rows)] if timestamp is not None else groupby(rows, lambda d: d.timestamp)
        emitted = []
        for now, batch in groups:
            if not isfinite(now) or now < 0 or now <= self._last_timestamp:
                raise ValueError("Frame timestamps must strictly increase")
            emitted.extend(self._frame(now, list(batch), occluded_primary=occluded_primary))
            self._last_timestamp = now
        return emitted

    def _frame(self, now: float, rows: list[Detection], *, occluded_primary: str | None = None) -> list[AnonymousTrack]:
        cfg = self.config
        if now - self._last_timestamp > cfg.interruption_gap_seconds:
            self.tracks.clear()
        self.tracks = {key: tr for key, tr in self.tracks.items() if now-tr.last_seen <= self.recovery_seconds}
        keys = list(self.tracks)
        edges = {}
        by_row = [[] for _ in rows]
        by_track = [[] for _ in keys]
        contested = set()
        for i, detection in enumerate(rows):
            x, y, r, b = detection.box
            if (not all(map(isfinite, detection.box)) or r <= x or b <= y
                    or not 0 <= detection.confidence <= 1 or not 0 <= detection.tracking_confidence <= 1):
                raise ValueError("Invalid detection")
            if detection.ambiguous:
                contested.add(i)
                continue
            if detection.tracking_confidence < cfg.low_confidence_threshold:
                continue
            for j, key in enumerate(keys):
                prior = self.tracks[key]
                tolerance = cfg.occlusion_tolerance_seconds
                if key == occluded_primary and detection.person_confidence is not None and detection.role_eligible:
                    tolerance = max(3., tolerance)
                if now - prior.last_seen > min(cfg.source_observation_freshness_seconds, tolerance):
                    continue
                score, moving = self._motion(prior, detection)
                if score < self.iou_threshold:
                    continue
                same_backend = (detection.backend_epoch == prior.backend_epoch
                                and detection.backend_track_id in prior.backend_ids)
                edges[i, j] = score, moving
                weight = score + (.025 if cfg.allow_track_recovery and same_backend else 0.0)
                by_row[i].append((weight, j))
                by_track[j].append((weight, i))

        # A small backend bonus can break a well separated tie, but cannot resolve an ambiguous crossing.
        margin = cfg.reassociation_ambiguity_margin
        for i, options in enumerate(by_row):
            ranked = sorted(options, reverse=True)
            if len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= margin:
                contested.add(i)
        for options in by_track:
            ranked = sorted(options, reverse=True)
            if len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= margin:
                contested.update(i for score, i in ranked if ranked[0][0] - score <= margin)
        weights = [[0.0] * len(keys) for _ in rows]
        for i, options in enumerate(by_row):
            if i not in contested:
                for score, j in options:
                    weights[i][j] = score
        matches = maximum_weight_one_to_one(weights) if edges else {}
        # A failed motion check can reflect a box jumping from a torso to a full
        # body. Do not immediately create a second persistent identity in the
        # same place while the existing, unassigned track is still recoverable.
        if cfg.allow_track_recovery:
            assigned = set(matches.values())
            unassigned = [self.tracks[key] for j, key in enumerate(keys)
                          if j not in assigned and now - self.tracks[key].last_seen <= cfg.occlusion_tolerance_seconds]
            for i, detection in enumerate(rows):
                if i not in matches and any(self._overlaps_unassigned(track, detection) for track in unassigned):
                    contested.add(i)

        emitted = []
        for i, detection in enumerate(rows):
            track = None
            parent = handoff_velocity = association_score = None
            reason = "ambiguous" if i in contested or (by_row[i] and i not in matches) else "new"
            if i in matches:
                j = matches[i]
                prior = self.tracks[keys[j]]
                association_score, moving = edges[i, j]
                missed = prior.last_seen < self._last_timestamp
                backend_changed = bool(prior.backend_ids and detection.backend_track_id is not None
                                       and (detection.backend_epoch != prior.backend_epoch
                                            or detection.backend_track_id not in prior.backend_ids))
                if (missed or backend_changed) and cfg.allow_track_recovery:
                    track = prior
                    track.transition = "recovered"
                elif missed or (backend_changed and len(prior.observations) >= 2):
                    # Keep the strict legacy profile's fragment semantics.
                    self.tracks.pop(prior.track_id)
                    reason = "fragment"
                    if (moving and prior.last_seen == self._last_occupied
                            and self._last_count == len(rows) == 1
                            and (detection.teacher_confidence or 0) >= MIN_ROLE_CONFIDENCE
                            and prior.observations[-1].confidence >= MIN_ROLE_CONFIDENCE):
                        parent = prior.track_id
                        old = prior.observations[-1].box
                        dt = now-prior.last_seen
                        dx = (detection.box[0]+detection.box[2]-old[0]-old[2])/(2*dt)
                        dy = (detection.box[1]+detection.box[3]-old[1]-old[3])/(2*dt)
                        handoff_velocity = (dx, dy)
                else:
                    track = prior
                    if backend_changed:
                        track.observations.clear()
                        track.first_seen = now
                        track.transition = "provisional_reset"
                    elif cfg.allow_track_recovery:
                        track.transition = "tracked"
            if track is None:
                key = f"T{self._next_id:04d}"
                self._next_id += 1
                capacity_limited = len(self.tracks) >= cfg.max_active_tracks
                below_floor = detection.tracking_confidence < cfg.new_track_threshold
                transition = ("capacity_limited" if capacity_limited else
                              "below_track_threshold" if below_floor else reason)
                track = AnonymousTrack(key, now, now, parent_id=parent, transition=transition,
                                       ambiguous=reason == "ambiguous" or capacity_limited or below_floor,
                                       handoff_velocity=handoff_velocity, config=cfg)
                if not track.ambiguous:
                    self.tracks[key] = track
            elif track.handoff_velocity:
                vx, vy = track.handoff_velocity
                old = track.observations[-1].box
                dt = now-track.last_seen
                dx, dy = ((detection.box[j]+detection.box[j+2]-old[j]-old[j+2])/(2*dt) for j in (0, 1))
                if ((detection.teacher_confidence or 0) < MIN_ROLE_CONFIDENCE
                        or hypot(dx-vx, dy-vy) > .6*hypot(vx, vy)):
                    track.parent_id = None
                track.handoff_velocity = None
            track.observe(detection, association_score=association_score)
            emitted.append(track)
        if rows:
            self._last_occupied, self._last_count = now, len(rows)
        return emitted

    @staticmethod
    def _overlaps_unassigned(track: AnonymousTrack, detection: Detection) -> bool:
        last = track.observations[-1]
        physical_overlap = intersection_over_union(last.box, detection.box)
        teacher_overlap = (intersection_over_union(last.teacher_box, detection.teacher_box)
                           if last.teacher_box is not None and detection.teacher_box is not None else 0.0)
        return max(physical_overlap, teacher_overlap) >= .45

    def historical_observations(self, track_id: str) -> tuple[TrackObservation, ...]:
        return tuple(self.tracks[track_id].observations)


def moving_out_of_view(track: AnonymousTrack, width: int, height: int) -> bool:
    """A fresh trajectory toward a clipped image edge can end physical association."""
    last = track.observations[-1]
    earlier = next((obs for obs in reversed(track.observations)
                    if .35 <= last.timestamp - obs.timestamp <= 1.25), None)
    if earlier is None:
        return False
    box, old = last.box, earlier.box
    for axis, size in enumerate((width, height)):
        # A stationary person near an edge provides no exit evidence.
        drift = ((box[axis]+box[axis+2]) - (old[axis]+old[axis+2])) / (2 * size)
        if ((box[axis] <= .02 * size and drift <= -.035)
                or (box[axis+2] >= .98 * size and drift >= .035)):
            return True
    return False

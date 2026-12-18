"""Anonymous, session-local teacher track management with bounded recovery."""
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


@dataclass(frozen=True)
class TrackObservation:
    timestamp: float
    box: Box
    confidence: float
    recovered: bool = False


@dataclass
class AnonymousTrack:
    track_id: str
    first_seen: float
    last_seen: float
    observations: deque[TrackObservation] = field(default_factory=lambda: deque(maxlen=256))
    backend_ids: set[int | str] = field(default_factory=set)

    parent_id: str | None = None
    transition: str = "new"
    ambiguous: bool = False
    handoff_velocity: tuple[float, float] | None = None
    config: TrackingConfig = field(default_factory=TrackingConfig, repr=False)

    def __post_init__(self) -> None:
        if self.observations.maxlen != self.config.max_track_history:
            self.observations = deque(self.observations, maxlen=self.config.max_track_history)

    def observe(self, detection: Detection, *, recovered: bool = False) -> None:
        self.last_seen = detection.timestamp
        self.observations.append(TrackObservation(detection.timestamp, detection.box,
                                                  detection.confidence, recovered))
        if detection.backend_track_id is not None:
            self.backend_ids = {detection.backend_track_id}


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

    def update(self, detections: Iterable[Detection], *, image=None) -> list[Detection]:
        import numpy as np

        rows = list(detections)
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
                    (d.box[0] + d.box[2]) / 2.0,
                    (d.box[1] + d.box[3]) / 2.0,
                    max(1.0, d.box[2] - d.box[0]),
                    max(1.0, d.box[3] - d.box[1]),
                ]
                for d in rows
            ],
            dtype=np.float32,
        )
        conf = np.array([float(d.confidence) for d in rows], dtype=np.float32)
        cls = np.array([0.0 if d.role == "teacher_candidate" else 1.0 for d in rows], dtype=np.float32)
        tracked = self._tracker.update(_ByteTrackBoxes(xywh, conf, cls), img=image)
        if tracked is None or len(tracked) == 0:
            return rows

        assigned: list[Detection] = []
        matched_indices: set[int] = set()
        for row in tracked:
            # ByteTrack output columns: [x1, y1, x2, y2, track_id, conf, cls, idx]
            tid = int(row[4])
            src_idx = int(row[7]) if len(row) >= 8 else -1
            if 0 <= src_idx < len(rows):
                matched_indices.add(src_idx)
                d = rows[src_idx]
                assigned.append(replace(d, backend_track_id=f"bt-{tid}"))
        for idx, d in enumerate(rows):
            if idx not in matched_indices:
                assigned.append(d)
        return assigned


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


class TrackManager:
    """Assign ephemeral IDs; recover tracks by backend ID or overlap within a cap."""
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
    def motion(track: AnonymousTrack, detection: Detection) -> tuple[bool, bool]:
        """Return spatial compatibility and positive evidence of continuing motion."""
        last = track.observations[-1]
        box, new = last.box, detection.box
        w, h = box[2]-box[0], box[3]-box[1]
        nw, nh = new[2]-new[0], new[3]-new[1]
        if not (.72 <= nw/w <= 1.4 and .72 <= nh/h <= 1.4):
            return False, False
        dt = detection.timestamp - last.timestamp
        dx = ((new[0]+new[2])-(box[0]+box[2]))/(2*w)
        dy = ((new[1]+new[3])-(box[1]+box[3]))/(2*h)
        if dt <= 0 or hypot(dx, dy) > .12 + track.config.motion_consistency_per_second*dt:
            return False, False
        if len(track.observations) < 2:
            return True, False
        prior = track.observations[-2]
        step = last.timestamp-prior.timestamp
        if step <= 0:
            return True, False
        vx = ((box[0]+box[2])-(prior.box[0]+prior.box[2]))/(2*w*step)
        vy = ((box[1]+box[3])-(prior.box[1]+prior.box[3]))/(2*h*step)
        residual = hypot(dx-vx*dt, dy-vy*dt)
        aligned = dx*vx+dy*vy > 0 and hypot(dx, dy) >= .04
        return (residual <= .5, aligned and residual <= .10
                and dt <= track.config.occlusion_tolerance_seconds)

    def update(self, detections: Iterable[Detection], *, timestamp: float | None = None) -> list[AnonymousTrack]:
        rows = list(detections)
        if timestamp is not None and any(d.timestamp != timestamp for d in rows):
            raise ValueError("Detections must match the frame clock")
        groups = [(timestamp, rows)] if timestamp is not None else groupby(rows, lambda d: d.timestamp)
        emitted = []
        for now, batch in groups:
            if not isfinite(now) or now < 0 or now <= self._last_timestamp:
                raise ValueError("Frame timestamps must strictly increase")
            emitted.extend(self._frame(now, list(batch)))
            self._last_timestamp = now
        return emitted

    def _frame(self, now: float, rows: list[Detection]) -> list[AnonymousTrack]:
        self.tracks = {k: t for k, t in self.tracks.items() if now-t.last_seen <= self.recovery_seconds}
        matches = []
        contested = set()
        retired = set()
        owners = {}
        backend_owners = {}
        changed_backend = set()
        for i, d in enumerate(rows):
            x, y, r, b = d.box
            if not all(map(isfinite, d.box)) or r <= x or b <= y or not 0 <= d.confidence <= 1:
                raise ValueError("Invalid detection")
            if d.backend_track_id is not None:
                if not self.config.allow_track_recovery or d.role == "teacher_candidate":
                    backend_owners.setdefault(d.backend_track_id, []).append(i)
            options = []
            for key, track in self.tracks.items():
                if self.config.allow_track_recovery and d.role != "teacher_candidate" and any(o.confidence > 0 for o in track.observations):
                    continue
                overlap = intersection_over_union(track.observations[-1].box, d.box)
                compatible, moving = self.motion(track, d)
                same_backend = (
                    d.backend_track_id is not None
                    and d.backend_track_id in track.backend_ids
                )
                if (compatible and overlap >= self.iou_threshold) or (
                    self.config.allow_track_recovery and d.role == "teacher_candidate" and same_backend
                ):
                    options.append((max(overlap, 0.01 if same_backend else 0.0) + (1.0 if (self.config.allow_track_recovery and same_backend) else 0.0), key, moving))
                    if not self.config.allow_track_recovery or d.role == "teacher_candidate":
                        owners.setdefault(key, []).append(i)
                elif same_backend:
                    retired.add(key)
                    changed_backend.add(i)
            options.sort(reverse=True)
            matches.append(options)
            near_tied = (len(options) > 1 and options[0][0] - options[1][0]
                         <= self.config.reassociation_ambiguity_margin)
            if (not self.config.allow_track_recovery and d.ambiguous) or near_tied or (options and i in changed_backend):
                contested.add(i)
            for j in range(i):
                if self.config.allow_track_recovery and (rows[j].role != "teacher_candidate" or d.role != "teacher_candidate"):
                    continue
                if intersection_over_union(rows[j].box, d.box) >= .5:
                    contested.update((i, j))
        for indices in (*owners.values(), *backend_owners.values()):
            if len(indices) > 1:
                contested.update(indices)
        for i in contested:
            retired.update(key for _, key, _ in matches[i])
        emitted = []
        for i, d in enumerate(rows):
            options = matches[i]
            track = None
            parent = handoff_velocity = None
            reason = "new"
            if i in contested:
                reason = "ambiguous"
            elif i in changed_backend:
                reason = "discontinuity"
            if options and i not in contested:
                _, key, moving = options[0]
                if key not in retired:
                    prior = self.tracks[key]
                    missed = prior.last_seen < self._last_timestamp
                    backend_changed = (prior.backend_ids and d.backend_track_id is not None
                                       and d.backend_track_id not in prior.backend_ids)
                    renumbered = len(prior.observations) >= 2 and backend_changed
                    if missed or renumbered or prior.ambiguous:
                        if (
                            self.config.allow_track_recovery
                            and not prior.ambiguous
                            and (now - prior.last_seen) <= self.config.occlusion_tolerance_seconds
                        ):
                            track = prior
                            track.transition = "recovered"
                        else:
                            retired.add(key)
                            reason = "fragment"
                            if (moving and not prior.ambiguous and prior.last_seen == self._last_occupied
                                    and self._last_count == 1 and len(rows) == 1
                                    and d.confidence >= MIN_ROLE_CONFIDENCE and prior.observations[-1].confidence >= MIN_ROLE_CONFIDENCE):
                                parent = key
                                old = prior.observations[-1].box
                                dt = now-prior.last_seen
                                handoff_velocity = tuple((d.box[j]+d.box[j+2]-old[j]-old[j+2])/(2*dt)
                                                         for j in (0, 1))
                    else:
                        track = prior
                        if backend_changed:
                            # A provisional geometric track can retain its display ID.
                            # Its sole prior observation provides no role or doorway history.
                            track.observations.clear()
                            track.first_seen = now
                            track.transition = "provisional_reset"
            if track is None:
                key = f"T{self._next_id:04d}"
                self._next_id += 1
                below_creation_floor = (d.role == "teacher_candidate"
                                        and d.confidence < self.config.new_track_threshold)
                capacity_limited = len(self.tracks) >= self.config.max_active_tracks
                below_tracking_floor = (d.role == "teacher_candidate"
                                        and d.confidence < self.config.low_confidence_threshold)
                unconfirmed = below_creation_floor or below_tracking_floor
                transition = ("capacity_limited" if capacity_limited else
                              "below_track_threshold" if unconfirmed else reason)
                track = AnonymousTrack(key, now, now, parent_id=parent,
                                       transition=transition,
                                       ambiguous=i in contested or capacity_limited or unconfirmed,
                                       handoff_velocity=handoff_velocity, config=self.config)
                if not capacity_limited and not unconfirmed:
                    self.tracks[key] = track
            elif track.handoff_velocity:
                # Require the successor to continue the predicted motion after the join.
                vx, vy = track.handoff_velocity
                old = track.observations[-1].box
                dt = now-track.last_seen
                dx, dy = ((d.box[j]+d.box[j+2]-old[j]-old[j+2])/(2*dt) for j in (0, 1))
                if (d.confidence < MIN_ROLE_CONFIDENCE or hypot(dx-vx, dy-vy) > .6*hypot(vx, vy)):
                    track.parent_id = None
                track.handoff_velocity = None
            track.observe(d, recovered=bool(track.observations) or track.transition == "provisional_reset")
            emitted.append(track)
        if rows:
            self._last_occupied = now
            self._last_count = len(rows)
        for key in retired:
            self.tracks.pop(key, None)
        return emitted

    def historical_observations(self, track_id: str) -> tuple[TrackObservation, ...]:
        return tuple(self.tracks[track_id].observations)

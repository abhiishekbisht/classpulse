"""Source timestamp normalization and lecture clock alignment.

All normalized timestamps are monotonic seconds from the media source's first
valid timestamp. Wall-clock timestamps are retained separately as UTC.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from math import isfinite
from typing import Iterable, Protocol, runtime_checkable


class TimestampKind(str, Enum):
    RELATIVE_SECONDS = "relative_seconds"
    UNIX_SECONDS = "unix_seconds"
    ISO_8601 = "iso_8601"
    FRAME_INDEX = "frame_index"


@dataclass(frozen=True)
class SourceTimestamp:
    value: float | str | datetime
    kind: TimestampKind
    frame_rate: float | None = None


@dataclass(frozen=True)
class NormalizedTimestamp:
    source_seconds: float
    utc: datetime | None
    source_value: float | str
    kind: TimestampKind


class TimestampNormalizer:
    """Normalize heterogeneous source clocks and flag backward clock jumps."""

    def __init__(self, *, jitter_tolerance: float = 0.05) -> None:
        if jitter_tolerance < 0:
            raise ValueError("jitter_tolerance must be non-negative")
        self.jitter_tolerance = jitter_tolerance
        self._origin: float | None = None
        self._last: float | None = None
        self._utc_origin: float | None = None

    def normalize(self, stamp: SourceTimestamp) -> NormalizedTimestamp:
        raw = stamp.value
        utc: datetime | None = None
        if stamp.kind is TimestampKind.ISO_8601:
            utc = raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if utc.tzinfo is None:
                raise ValueError("ISO timestamps must include a timezone")
            utc = utc.astimezone(timezone.utc)
            absolute = utc.timestamp()
        elif stamp.kind is TimestampKind.FRAME_INDEX:
            if stamp.frame_rate is None or not isfinite(stamp.frame_rate) or stamp.frame_rate <= 0:
                raise ValueError("frame timestamps require a positive frame_rate")
            if not isinstance(raw, (int, float)):
                raise ValueError("frame timestamps require a numeric value")
            absolute = float(raw) / stamp.frame_rate
        else:
            if isinstance(raw, (int, float)):
                absolute = float(raw)
            elif isinstance(raw, str):
                absolute = float(raw)
            else:
                raise ValueError("timestamp value must be numeric or an ISO string")
            if stamp.kind is TimestampKind.UNIX_SECONDS:
                utc = datetime.fromtimestamp(absolute, timezone.utc)
        if not isfinite(absolute) or absolute < 0:
            raise ValueError("timestamps must be non-negative")
        if self._origin is None:
            self._origin = absolute
            self._utc_origin = absolute if utc is not None else None
        normalized = absolute - self._origin
        if self._last is not None and normalized + self.jitter_tolerance < self._last:
            raise ValueError("source clock moved backwards")
        normalized = max(normalized, self._last or 0.0)
        self._last = normalized
        return NormalizedTimestamp(normalized, utc, str(raw), stamp.kind)

    def normalize_many(self, stamps: Iterable[SourceTimestamp]) -> list[NormalizedTimestamp]:
        return [self.normalize(stamp) for stamp in stamps]


@dataclass(frozen=True)
class LectureClock:
    """Map a monotonic source clock to elapsed lecture seconds."""

    source_anchor: float
    lecture_anchor: float = 0.0
    drift_rate: float = 1.0

    def __post_init__(self) -> None:
        if self.source_anchor < 0 or self.lecture_anchor < 0 or self.drift_rate <= 0:
            raise ValueError("invalid lecture clock parameters")

    def to_lecture_seconds(self, source_seconds: float) -> float:
        if source_seconds < 0:
            raise ValueError("source timestamp must be non-negative")
        return self.lecture_anchor + (source_seconds - self.source_anchor) * self.drift_rate


@dataclass(frozen=True)
class FrameObservation:
    timestamp: float
    frame_number: int
    available: bool
    reason: str | None = None


def detect_missing_frames(timestamps: Iterable[float], *, expected_interval: float,
                          tolerance: float = 0.25) -> list[FrameObservation]:
    """Return frame records and explicit missing-frame markers for timestamp gaps."""
    if expected_interval <= 0 or tolerance < 0:
        raise ValueError("expected_interval must be positive and tolerance non-negative")
    values = list(timestamps)
    if any(t < 0 for t in values) or any(b < a for a, b in zip(values, values[1:])):
        raise ValueError("timestamps must be non-negative and ordered")
    result: list[FrameObservation] = []
    frame_no = 0
    previous: float | None = None
    for current in values:
        if previous is not None:
            gap = current - previous
            missing = max(0, round(gap / expected_interval) - 1) if gap > expected_interval * (1 + tolerance) else 0
            for offset in range(1, missing + 1):
                frame_no += 1
                result.append(FrameObservation(previous + offset * expected_interval, frame_no, False, "timestamp_gap"))
        frame_no += 1
        result.append(FrameObservation(current, frame_no, True))
        previous = current
    return result


@runtime_checkable
class FrameSource(Protocol):
    """Common interface implemented by recorded and live frame sources."""
    def __iter__(self) -> Iterable[FrameObservation]: ...
    def close(self) -> None: ...


class RecordedFrameSource:
    def __init__(self, timestamps: Iterable[float], *, expected_interval: float) -> None:
        self._frames = detect_missing_frames(timestamps, expected_interval=expected_interval)
    def __iter__(self):
        return iter(self._frames)
    def close(self) -> None:
        return None


class LiveFrameSource:
    """Adapter boundary for a future camera/RTSP reader; no backend is required."""
    def __init__(self, observations: Iterable[FrameObservation]) -> None:
        self._observations = iter(observations)
        self.closed = False
    def __iter__(self):
        if self.closed:
            return iter(())
        return self._observations
    def close(self) -> None:
        self.closed = True


class PacedFrameIterator:
    """Pace frame replay at a factor of source time with bounded backpressure accounting."""

    def __init__(
        self,
        frames: Iterable[object],
        *,
        pace_factor: float = 0.0,
        max_lag_seconds: float = 2.0,
    ) -> None:
        if not isfinite(pace_factor) or pace_factor < 0:
            raise ValueError("pace_factor must be non-negative")
        if not isfinite(max_lag_seconds) or max_lag_seconds <= 0:
            raise ValueError("max_lag_seconds must be positive")
        self._frames = frames
        self.pace_factor = float(pace_factor)
        self.max_lag_seconds = float(max_lag_seconds)
        self.dropped_frames = 0
        self.queue_wait_ms = 0.0
        self.emitted_frames = 0

    def __iter__(self):
        from time import monotonic, sleep

        wall_origin: float | None = None
        source_origin = 0.0
        for packet in self._frames:
            t = float(getattr(packet, "timestamp", 0.0))
            if self.pace_factor > 0:
                now = monotonic()
                if wall_origin is None:
                    wall_origin = now
                    source_origin = t
                due_wall = wall_origin + (t - source_origin) / self.pace_factor
                wait = due_wall - now
                if wait > 0:
                    sleep_started = monotonic()
                    sleep(wait)
                    self.queue_wait_ms += (monotonic() - sleep_started) * 1000.0
                elif -wait > self.max_lag_seconds:
                    # Drop stale late packet under backpressure rather than accumulating delay.
                    self.dropped_frames += 1
                    continue
            self.emitted_frames += 1
            yield packet

"""Canonical observations and interval accounting on the source clock."""
from bisect import bisect_right
from enum import Enum
from math import fsum, isfinite
from operator import itemgetter

VERSION = 1


class State(str, Enum):
    PRESENT = "present"
    INFERRED = "inferred"
    ABSENT = "absent"
    UNKNOWN = "unknown"
    NO_DATA = "no_data"


SUPPORTED = {State.PRESENT, State.INFERRED}
BASIS = {
    State.PRESENT: "teacher_model",
    State.INFERRED: "physical_tracking",
    State.ABSENT: "confirmed_absence",
    State.UNKNOWN: "insufficient_evidence",
    State.NO_DATA: "unavailable_footage",
}


def observation_state(row):
    """Read explicit states first. The role flag is only a legacy schema fallback."""
    if row.get("camera_health") == "no_data":
        return State.NO_DATA
    value = row.get("observation_state")
    if value in State._value2member_map_:
        return State(value)
    if value in {"model_supported_role", "teacher_selected", "confirmed_teacher"}:
        return State.PRESENT
    if value is None and row.get("role_confirmed"):
        return State.PRESENT
    return State.UNKNOWN


def bind_observation(row, *, track_id=None, primary=None, established=False, period=None,
                     skipped_frames=0, raw_box=None, raw_eligible=None):
    """Attach the evidence from one packet to an observation and its display view."""
    state = observation_state(row)
    primary = primary or {}
    teacher_score = primary.get("teacher_confidence")
    teacher_box = primary.get("teacher_box") if teacher_score is not None else None
    physical_box = primary.get("person_box")
    current = bool(primary)
    display_box = (
        (physical_box if state == State.INFERRED else teacher_box or physical_box)
        if current else raw_box if not established and state != State.NO_DATA else None
    )
    display_score = (teacher_score if current else row.get("confidence") if display_box else None)
    if state == State.INFERRED or state == State.NO_DATA:
        display_score = None
    if raw_eligible is None:
        raw_eligible = row.get("teacher_present") == "YES"
    row["observation_state"] = state.value
    row["observation"] = {
        "version": VERSION,
        "source_timestamp_seconds": row.get("source_video_seconds"),
        "elapsed_seconds": row["elapsed"],
        "state": state.value,
        "basis": BASIS[state],
        "camera_health": row.get("camera_health", "healthy"),
        "track_id": track_id,
        "role_established": bool(established),
        "direct_neural_observation": teacher_box is not None,
        "physical_observation": current,
        "person_detector_observation": primary.get("person_confidence") is not None,
        "teacher_confidence": teacher_score,
        "person_confidence": primary.get("person_confidence"),
        "teacher_box": teacher_box,
        "physical_box": physical_box,
        "association_score": primary.get("tracking_association_score"),
        "raw_neural": {"eligible": bool(raw_eligible), "confidence": row.get("confidence"), "box": raw_box},
        "sample_period_seconds": period,
        "intentionally_skipped_frames": skipped_frames,
        "display": {
            "box": display_box, "teacher_confidence": display_score,
            "teacher_present": "YES" if state in SUPPORTED else "NO" if state == State.ABSENT else "N/A",
        },
    }
    return row


def project_observation(row, intervals=None):
    """Apply the current interval decision while retaining the original sample evidence."""
    sample = observation_state(row)
    state = sample
    stamp = row.get("elapsed", row.get("source_video_seconds"))
    if intervals and stamp is not None:
        idx = bisect_right(intervals, stamp, key=itemgetter("start")) - 1
        if idx >= 0 and stamp < intervals[idx]["end"]:
            state = State(intervals[idx]["state"])
    out = dict(row, sample_state=sample.value, observation_state=state.value)
    evidence = row.get("observation")
    if evidence is not None and state != sample:
        display = dict(evidence["display"],
                       teacher_present="YES" if state in SUPPORTED else "NO" if state == State.ABSENT else "N/A")
        if state == State.NO_DATA:
            display.update(box=None, teacher_confidence=None)
        out["observation"] = dict(evidence, state=state.value, basis=BASIS[state], display=display)
    return out


def append_interval(intervals, start, end, state):
    """Append a non-overlapping interval, coalescing compatible adjacent spans."""
    if end <= start:
        return
    if intervals:
        last = intervals[-1]
        if start < last["end"] - 1e-8:
            raise ValueError("Overlapping presence intervals")
        if abs(start - last["end"]) <= 1e-8:
            start = last["end"]
            if last["state"] == state:
                last["end"] = end
                return
    intervals.append({"start": start, "end": end, "state": State(state).value})


def project_intervals(intervals, duration, *, offset=0.0):
    """Shift source intervals to another clock, clipping and filling uncovered time."""
    projected = []
    cursor = 0.0
    for interval in intervals:
        start = max(0., interval["start"] + offset)
        end = min(duration, interval["end"] + offset)
        if end <= start:
            continue
        if start > cursor + 1e-8:
            append_interval(projected, cursor, start, State.NO_DATA)
        append_interval(projected, start, end, interval["state"])
        cursor = end
    append_interval(projected, cursor, duration, State.NO_DATA)
    return projected


def interval_totals(intervals):
    return {
        state.value: fsum(row["end"] - row["start"] for row in intervals if row["state"] == state)
        for state in State
    }


def official_seconds(totals):
    """Credit direct and validated physical support exactly once."""
    return totals[State.PRESENT] + totals[State.INFERRED]


def coverage_end(start, next_sample, period, *, timestamp_tolerance=0.0):
    """Allow source timestamp jitter around the effective interval."""
    tolerance = max(timestamp_tolerance, min(.05, .15 * period))
    if next_sample - start <= period + tolerance + 1e-8:
        return next_sample
    return min(next_sample, start + period)


class SampledPresenceLedger:
    """A start-stamped sample owns time up to the next valid source interval."""

    def __init__(self, period, *, live=False):
        self.period = period
        self.live = live
        self.intervals = []
        self.pending = None

    def observe(self, stamp, state):
        if not isfinite(stamp) or stamp < 0:
            raise ValueError("Invalid observation timestamp")
        if self.pending and stamp <= self.pending[0]:
            return False
        if self.pending:
            start, previous = self.pending
            covered = stamp if (self.live or previous == State.NO_DATA) else coverage_end(start, stamp, self.period)
            if self.live and previous != State.NO_DATA and stamp - start > 2.5:
                covered = start + self.period
            append_interval(self.intervals, start, covered, previous)
            append_interval(self.intervals, covered, stamp, State.NO_DATA)
        else:
            append_interval(self.intervals, 0., stamp, State.NO_DATA)
        self.pending = stamp, state
        return True

    def snapshot(self, end):
        intervals = [dict(row) for row in self.intervals]
        if self.pending:
            start, state = self.pending
            stop = end if state == State.NO_DATA else coverage_end(start, end, self.period)
            append_interval(intervals, start, stop, state)
        return project_intervals(intervals, end)


class LivePresenceLedger:
    """Live source intervals with confirmed arrival, departure and return times."""

    def __init__(self, period=.2):
        self.samples = SampledPresenceLedger(period, live=True)
        self.arrival_at = self.arrival_confirmed_at = None
        self.departures = []
        self.revisions = []
        self.present = False

    def observe(self, row):
        stamp = row["elapsed"]
        state = observation_state(row)
        if not self.samples.observe(stamp, state):
            return
        if state in SUPPORTED:
            if self.arrival_at is None:
                first = row.get("supported_appearance_at")
                self.arrival_at = stamp if first is None else min(stamp, first)
                self.arrival_confirmed_at = stamp
            if self.departures and self.departures[-1]["return_at"] is None:
                self.departures[-1].update(return_at=stamp, return_confirmed_at=stamp)
            self.present = True
        elif state == State.ABSENT:
            intervals = self.samples.intervals
            start = row.get("absence_started_at")
            start = stamp if start is None else start
            if intervals and intervals[-1]["state"] == State.UNKNOWN and intervals[-1]["end"] == stamp:
                tail = intervals.pop()
                start = max(start, tail["start"])
                append_interval(intervals, tail["start"], start, State.UNKNOWN)
                append_interval(intervals, start, stamp, State.ABSENT)
                if stamp > start:
                    self.revisions.append(dict(start=start, end=stamp, state="absent",
                                               basis="sustained_healthy_negative_evidence", confirmed_at=stamp))
            if self.present:
                self.departures.append(dict(at=start, confirmed_at=stamp, return_at=None, return_confirmed_at=None))
                self.present = False

    def snapshot(self, elapsed):
        return dict(version=VERSION, intervals=self.samples.snapshot(elapsed), revisions=list(self.revisions),
                    arrival_at=self.arrival_at, arrival_confirmed_at=self.arrival_confirmed_at,
                    departures=[dict(dep) for dep in self.departures])

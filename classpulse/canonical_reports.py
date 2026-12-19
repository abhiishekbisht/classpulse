"""Canonical Class Start & Early End report evaluation from timeline intervals.

Computes timezone-aware punctuality, arrival/departure bounds, temporary
absences, policy snapshots, and report lifecycle states directly from the
canonical presence timeline without frontend HH:MM arithmetic.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, TypedDict

from .presence import PresenceInterval, interval_totals, project_intervals

PRESENT_STATES = {"present", "confirmed_present", "model_supported_role"}
INFERRED_STATES = {"inferred", "inferred_present", "temporarily_lost"}
SUPPORTED_STATES = PRESENT_STATES | INFERRED_STATES
ABSENT_STATES = {"absent", "confirmed_absent"}
UNCERTAIN_STATES = {"unknown", "uncertain"}
MISSING_STATES = {"no_data", "missing_footage"}

DEFAULT_POLICY_SNAPSHOT = {
    "arrival_grace_seconds": 300.0,
    "arrival_window_seconds": 900.0,
    "arrival_confirmation_seconds": 10.0,
    "early_end_cutoff_seconds": 300.0,
    "departure_confirmation_seconds": 120.0,
    "presence_criterion": 0.75,
}


class CanonicalReportInputs(TypedDict):
    report_id: str
    scheduled_start: datetime
    scheduled_end: datetime
    generated_at: datetime
    timeline: Sequence[Mapping[str, Any]]
    policy: dict[str, float]


def _normalize_state(state: str) -> str:
    s = (state or "").strip().lower()
    if s in PRESENT_STATES:
        return "present"
    if s in INFERRED_STATES:
        return "inferred"
    if s in ABSENT_STATES:
        return "absent"
    if s in MISSING_STATES:
        return "no_data"
    return "unknown"


def clip_timeline(
    timeline: Sequence[Mapping[str, Any]],
    duration_s: float,
    *,
    max_elapsed_s: float | None = None,
) -> list[PresenceInterval]:
    """Project observations onto elapsed time, including gaps as missing footage."""
    upper = duration_s if max_elapsed_s is None else min(duration_s, max(0.0, max_elapsed_s))
    intervals = [PresenceInterval(start=float(seg["start"]), end=float(seg["end"]),
                                  state=_normalize_state(str(seg.get("state", "unknown"))))
                 for seg in sorted(timeline, key=lambda row: float(row["start"]))]
    return project_intervals(intervals, upper)


def evaluate_class_start(
    *,
    report_id: str,
    scheduled_start: datetime,
    scheduled_end: datetime,
    generated_at: datetime,
    timeline: Sequence[Mapping[str, Any]],
    policy: dict[str, float] | None = None,
    first_observable_s: float | None = None,
    estimated_arrival_s: float | None = None,
    confirmed_role_s: float | None = None,
    arrival_confirmed_s: float | None = None,
    already_present_at_start: bool = False,
    prior_status: str | None = None,
) -> dict[str, Any]:
    """Evaluate canonical Class Start Report status, delays, coverage, and lifecycle."""
    pol = {**DEFAULT_POLICY_SNAPSHOT, **(policy or {})}
    duration_s = max(0.0, (scheduled_end - scheduled_start).total_seconds())
    elapsed_gen_s = max(0.0, (generated_at - scheduled_start).total_seconds())
    clipped = clip_timeline(timeline, duration_s, max_elapsed_s=elapsed_gen_s)

    win_end = min(duration_s, pol["arrival_window_seconds"])
    win_totals = interval_totals(project_intervals(clipped, min(win_end, elapsed_gen_s)))
    covered_s = win_totals["present"] + win_totals["inferred"] + win_totals["absent"] + win_totals["unknown"]
    coverage_ratio = round(covered_s / win_end, 4) if win_end > 0 else 0.0

    # Prevent future events relative to generated_at
    def _bounded(val: float | None) -> float | None:
        if val is None or val > elapsed_gen_s + 1e-6:
            return None
        return round(max(0.0, val), 3)

    first_obs = _bounded(first_observable_s)
    est_arr = _bounded(estimated_arrival_s)
    conf_role = _bounded(confirmed_role_s)
    arr_conf = _bounded(arrival_confirmed_s)

    if est_arr is None:
        if already_present_at_start and any(seg["state"] in SUPPORTED_STATES and seg["start"] <= 1e-6 for seg in clipped):
            est_arr = 0.0
        else:
            first_sup = next((seg for seg in clipped if seg["state"] in SUPPORTED_STATES), None)
            if first_sup is not None:
                est_arr = round(first_sup["start"], 3)

    qualified_arrival = None
    if est_arr is not None:
        start = None
        for segment in clipped:
            if segment["state"] not in SUPPORTED_STATES:
                start = None
                continue
            if segment["end"] <= est_arr:
                continue
            if start is None:
                start = max(est_arr, segment["start"])
            confirmed = start if already_present_at_start and start == 0. else start + pol["arrival_confirmation_seconds"]
            if segment["end"] + 1e-6 >= confirmed:
                qualified_arrival = start
                arr_conf = max(confirmed, arr_conf or 0.)
                break

    if qualified_arrival is not None:
        est_arr = qualified_arrival
        if est_arr <= pol["arrival_grace_seconds"] + 1e-6:
            status = "ON_TIME"
            lifecycle = "FINALIZED"
        elif est_arr <= pol["arrival_window_seconds"] + 1e-6:
            status = "LATE_START"
            lifecycle = "FINALIZED"
        else:
            status = "VERY_LATE_ARRIVAL"
            lifecycle = "SUPERSEDED" if prior_status == "NOT_ATTENDED_WITHIN_WINDOW" else "FINALIZED"
        actual_delay_s = round(max(0.0, est_arr), 3)
        delay_beyond_grace_s = round(max(0.0, est_arr - pol["arrival_grace_seconds"]), 3)
    else:
        actual_delay_s = None
        delay_beyond_grace_s = None
        if elapsed_gen_s + 1e-6 < win_end:
            status = "PENDING"
            lifecycle = "PENDING"
        elif win_totals["no_data"] > 0 and coverage_ratio < 0.5:
            status = "INSUFFICIENT_FOOTAGE"
            lifecycle = "PROVISIONAL"
        elif win_totals["unknown"] > 0 or est_arr is not None:
            status = "UNCERTAIN"
            lifecycle = "PROVISIONAL"
        elif win_totals["no_data"] > 0:
            status = "INSUFFICIENT_FOOTAGE"
            lifecycle = "PROVISIONAL"
        else:
            status = "NOT_ATTENDED_WITHIN_WINDOW"
            lifecycle = "FINALIZED"

    return {
        "report_id": report_id,
        "report_type": "class_start",
        "status": status,
        "lifecycle": lifecycle,
        "scheduled_start_at": scheduled_start.isoformat(),
        "scheduled_end_at": scheduled_end.isoformat(),
        "generated_at": generated_at.isoformat(),
        "scheduled_duration_s": round(duration_s, 3),
        "policy_snapshot": pol,
        "already_present_at_start": bool(already_present_at_start),
        "first_observable_s": first_obs,
        "estimated_arrival_s": est_arr,
        "confirmed_role_s": conf_role,
        "arrival_confirmed_s": arr_conf,
        "estimated_arrival_at": (scheduled_start + timedelta(seconds=est_arr)).isoformat() if est_arr is not None else None,
        "actual_arrival_delay_s": actual_delay_s,
        "delay_beyond_grace_s": delay_beyond_grace_s,
        "arrival_window_seconds": round(win_end, 3),
        "arrival_window_coverage_ratio": coverage_ratio,
        "window_durations": win_totals,
        "timeline": clipped,
        "identity_verification_status": "UNVERIFIED_ROLE_INFERENCE_ONLY",
    }


def evaluate_early_end(
    *,
    report_id: str,
    scheduled_start: datetime,
    scheduled_end: datetime,
    generated_at: datetime,
    timeline: Sequence[Mapping[str, Any]],
    policy: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Evaluate canonical Early End Report, temporary absences, returns, and final departure."""
    pol = {**DEFAULT_POLICY_SNAPSHOT, **(policy or {})}
    duration_s = max(0.0, (scheduled_end - scheduled_start).total_seconds())
    elapsed_gen_s = max(0.0, (generated_at - scheduled_start).total_seconds())
    clipped = clip_timeline(timeline, duration_s, max_elapsed_s=elapsed_gen_s)
    totals = interval_totals(clipped)

    cutoff_s = max(0.0, duration_s - pol["early_end_cutoff_seconds"])
    period_ended = elapsed_gen_s + 1e-6 >= duration_s

    # Walk clipped timeline to find departure/return episodes after initial supported presence
    seen_presence = False
    temp_absences: list[dict[str, Any]] = []
    suspected_or_final_departure_s: float | None = None
    last_supported_end_s: float | None = None

    pending_absences: list[PresenceInterval] = []
    for seg in clipped:
        if seg["state"] in SUPPORTED_STATES:
            if pending_absences:
                temp_absences.append({
                    "departure_s": round(pending_absences[0]["start"], 3),
                    "return_s": round(seg["start"], 3),
                    "duration_s": round(sum(span["end"] - span["start"] for span in pending_absences), 3),
                })
                pending_absences.clear()
            seen_presence = True
            last_supported_end_s = seg["end"]
        elif seen_presence and seg["state"] == "absent":
            pending_absences.append(seg)

    if pending_absences:
        tail = pending_absences[-1]
        if tail["end"] - tail["start"] >= pol["departure_confirmation_seconds"]:
            suspected_or_final_departure_s = round(tail["start"], 3)

    temp_absence_s = round(sum(a["duration_s"] for a in temp_absences), 3)
    last_return_s = temp_absences[-1]["return_s"] if temp_absences else None

    confirmed_final = bool(suspected_or_final_departure_s is not None and period_ended
                           and clipped[-1]["state"] == "absent" and clipped[-1]["end"] >= duration_s - 1e-6)
    final_early_s = 0.0
    if suspected_or_final_departure_s is not None and suspected_or_final_departure_s < cutoff_s - 1e-6:
        if confirmed_final:
            final_early_s = round(duration_s - suspected_or_final_departure_s, 3)
            status = "ENDED_EARLY_DID_NOT_RETURN"
            lifecycle = "FINALIZED"
        elif period_ended:
            status = "INCOMPLETE_MONITORING" if clipped[-1]["state"] == "no_data" else "UNCERTAIN"
            lifecycle = "PROVISIONAL"
        else:
            status = "PROVISIONAL_EARLY_DEPARTURE"
            lifecycle = "PROVISIONAL"
    elif period_ended and (not clipped or clipped[-1]["state"] == "no_data"):
        status = "INCOMPLETE_MONITORING"
        lifecycle = "PROVISIONAL"
    elif temp_absences:
        status = "RETURNED_BEFORE_END" if period_ended else "TEMPORARY_ABSENCE_RETURNED"
        lifecycle = "FINALIZED" if period_ended else "PROVISIONAL"
    elif clipped and clipped[-1]["state"] == "no_data":
        status = "INCOMPLETE_MONITORING"
        lifecycle = "PROVISIONAL"
    elif last_supported_end_s is None or (totals["unknown"] > 0 and last_supported_end_s < cutoff_s):
        status = "UNCERTAIN"
        lifecycle = "PROVISIONAL"
    else:
        status = "ENDED_ON_TIME" if period_ended else "IN_PROGRESS"
        lifecycle = "FINALIZED" if period_ended else "PENDING"

    return {
        "report_id": report_id,
        "report_type": "early_end",
        "status": status,
        "lifecycle": lifecycle,
        "scheduled_start_at": scheduled_start.isoformat(),
        "scheduled_end_at": scheduled_end.isoformat(),
        "generated_at": generated_at.isoformat(),
        "scheduled_duration_s": round(duration_s, 3),
        "policy_snapshot": pol,
        "last_confirmed_presence_s": round(last_supported_end_s, 3) if last_supported_end_s is not None else None,
        "final_departure_s": suspected_or_final_departure_s if confirmed_final else None,
        "suspected_departure_s": suspected_or_final_departure_s,
        "final_early_departure_s": final_early_s,
        "temporary_absences": temp_absences,
        "temporary_absence_seconds": temp_absence_s,
        "last_return_s": last_return_s,
        "durations": {
            "confirmed_presence_s": totals["present"],
            "inferred_presence_s": totals["inferred"],
            "total_presence_s": round(totals["present"] + totals["inferred"], 3),
            "confirmed_absence_s": totals["absent"],
            "uncertain_s": totals["unknown"],
            "missing_footage_s": totals["no_data"],
        },
        "timeline": clipped,
        "identity_verification_status": "UNVERIFIED_ROLE_INFERENCE_ONLY",
    }

"""Idempotent lecture reports and a lightweight evidence review queue."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .policy import Lecture


class ReviewStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    NEEDS_MORE_EVIDENCE = "needs_more_evidence"


@dataclass
class EvidenceRecord:
    evidence_id: str
    event_at: float
    source: str
    reference: str
    content_sha256: str | None = None
    note: str = ""
    review_status: ReviewStatus = ReviewStatus.PENDING

    def __post_init__(self) -> None:
        if not self.evidence_id or not isfinite(self.event_at) or self.event_at < 0 or not self.source or not self.reference:
            raise ValueError("evidence requires an ID, non-negative event time, source, and reference")
        if self.content_sha256 is not None and (len(self.content_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.content_sha256.lower())):
            raise ValueError("content_sha256 must be a SHA-256 hex digest")


@dataclass
class ReportRecord:
    report_id: str
    lecture_id: str
    event_key: tuple[str, float]
    report: dict[str, Any]
    review_status: ReviewStatus = ReviewStatus.PENDING
    evidence: list[EvidenceRecord] = field(default_factory=list)
    reviewer_note: str = ""


class ReportService:
    """In-memory session ledger. Persistence can be supplied by a future store."""
    def __init__(self, lecture_id: str, *, preliminary_minutes: float | None = None) -> None:
        if not lecture_id or (preliminary_minutes is not None and preliminary_minutes <= 0):
            raise ValueError("lecture_id and positive preliminary interval are required")
        self.lecture_id = lecture_id
        self.preliminary_seconds = preliminary_minutes * 60 if preliminary_minutes is not None else None
        self._records: dict[tuple[str, float], ReportRecord] = {}

    def _insert(self, report: dict[str, Any]) -> ReportRecord:
        event_type = str(report["type"])
        event_at = float(report["event_at"])
        key = (event_type, 0.0 if event_type == "Class Start Report" else event_at)
        if key not in self._records:
            report_id = f"{self.lecture_id}:{event_type.lower().replace(' ', '-')}:" + f"{event_at:g}"
            self._records[key] = ReportRecord(report_id, self.lecture_id, key, dict(report))
        else:
            if event_type != 'Preliminary Report':
                self._records[key].report = dict(report)
        return self._records[key]

    def refresh(self, lecture: Lecture, now: float) -> list[ReportRecord]:
        snapshot = lecture.snapshot(now)
        for report in snapshot["reports"]:
            if report["type"] == "Class Start Report" and report["status"] == "Not attended":
                prior = self._records.get(("Class Start Report", 0.0))
                report["generated_at"] = (prior.report["generated_at"]
                                          if prior and prior.report["status"] == "Not attended" else now)
            self._insert(report)
        start_key = ("Class Start Report", 0.0)
        previous = self._records.get(start_key)
        if (previous and snapshot["start_status"] == "Started on time"
                and previous.report["status"] != "Withdrawn"):
            previous.report = dict(type="Class Start Report", status="Withdrawn",
                                   previous_status=previous.report["status"], minutes_late=0,
                                   event_at=lecture.first_seen, confirmed_at=lecture.confirmed_at,
                                   generated_at=now, reason="Corrected arrival falls within grace.")
        if (start_key in self._records and now >= lecture.policy.attendance_deadline
                and snapshot["start_status"] == "Needs review / no data"
                and self._records[start_key].report["status"] == "Not attended"):
            prior = self._records[start_key].report
            self._records[start_key].report = {
                "type": "Class Start Report", "status": "Needs review / no data",
                "event_at": lecture.policy.attendance_deadline, "confirmed_at": None, "generated_at": now,
                "reason": "Subsequent evidence makes the previous absence decision uncertain",
                "previous_status": prior["status"],
            }
        if self.preliminary_seconds is not None and now >= self.preliminary_seconds:
            start_status = snapshot["start_status"]
            if start_status not in {"Started on time", "Late start", "Not attended"}:
                self._insert({"type": "Preliminary Report", "status": "Review pending","confirmed_at":None,
                              "event_at": self.preliminary_seconds, "generated_at": now,
                              "reason": start_status})
        return list(self._records.values())

    def sync_reports(self, reports: list[dict[str, Any]]) -> list[ReportRecord]:
        """Idempotently import already evaluated policy reports from an inference adapter."""
        for report in reports:
            self._insert(report)
        return list(self._records.values())

    def attach_evidence(self, report_id: str, evidence: EvidenceRecord) -> None:
        record = next((r for r in self._records.values() if r.report_id == report_id), None)
        if record is None:
            raise KeyError(report_id)
        if not any(item.evidence_id == evidence.evidence_id for item in record.evidence):
            record.evidence.append(evidence)

    def review(self, report_id: str, status: ReviewStatus, note: str = "") -> ReportRecord:
        record = next((r for r in self._records.values() if r.report_id == report_id), None)
        if record is None:
            raise KeyError(report_id)
        record.review_status = status
        record.reviewer_note = note
        return record


def _occurrence_anchor(context: dict[str, Any]) -> tuple[datetime, datetime, ZoneInfo] | None:
    date_str = context.get("date")
    tz_name = context.get("timezone")
    start_str = context.get("scheduled_start") or context.get("start")
    end_str = context.get("scheduled_end") or context.get("end")
    if not (date_str and tz_name and start_str and end_str):
        return None
    try:
        zone = ZoneInfo(str(tz_name))
        start_local = datetime.fromisoformat(f"{date_str}T{start_str}").replace(tzinfo=zone)
        end_local = datetime.fromisoformat(f"{date_str}T{end_str}").replace(tzinfo=zone)
        return start_local, end_local, zone
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return None


def _offset_iso(anchor: datetime | None, seconds: float | int | None) -> str | None:
    if anchor is None or seconds is None:
        return None
    return (anchor + timedelta(seconds=float(seconds))).isoformat()


def _when_generated_rule(report_type: str, status: str) -> str:
    if report_type == "Class Start Report":
        if status == "Late start":
            return "As soon as teacher arrival is confirmed after the 5-minute grace period"
        if status == "Not attended":
            return "At scheduled start + 15 minutes"
        if status == "Withdrawn":
            return "Revised when retrospective evidence placed arrival within grace"
    if report_type == "Early End Report":
        return "As soon as teacher departure is confirmed earlier than 5 minutes before scheduled end"
    if report_type == "Final lecture summary":
        return "At the end of the scheduled class period"
    return "At scheduled preliminary check"


def build_official_report_fields(record: dict[str, Any]) -> dict[str, Any]:
    """Build normalized competition-contract report fields from a ledger revision."""
    report = record.get("report") or {}
    context = record.get("context") or {}
    occurrence = context.get("occurrence")
    occ = occurrence if isinstance(occurrence, dict) else {}
    merged = {**occ, **context}
    anchor_info = _occurrence_anchor(merged)
    anchor_start = anchor_info[0] if anchor_info else None
    anchor_end = anchor_info[1] if anchor_info else None

    report_type = str(report.get("type", ""))
    status = str(report.get("status", ""))
    duration_s = report.get("duration", merged.get("duration"))
    if duration_s is None and anchor_start is not None and anchor_end is not None:
        duration_s = (anchor_end - anchor_start).total_seconds()
    totals_value = report.get("totals")
    totals = totals_value if isinstance(totals_value, dict) else {}
    present_s = report.get("present_seconds", totals.get("present"))
    present_min = round(present_s / 60.0, 2) if isinstance(present_s, (int, float)) else None
    duration_min = round(duration_s / 60.0, 2) if isinstance(duration_s, (int, float)) else None
    presence_ratio = report.get("presence_ratio")
    if presence_ratio is None and isinstance(present_s, (int, float)) and isinstance(duration_s, (int, float)) and duration_s > 0:
        presence_ratio = present_s / duration_s
    presence_pct = round(presence_ratio * 100.0, 2) if isinstance(presence_ratio, (int, float)) else None

    event_at = report.get("event_at")
    confirmed_at = report.get("confirmed_at")
    generated_at = report.get("generated_at")
    return_at = report.get("return_at")

    actual_start = report.get("actual_start")
    if actual_start is None and report_type == "Class Start Report":
        actual_start = "Not attended" if status == "Not attended" else event_at
    elif actual_start is None and report_type == "Final lecture summary":
        actual_start = report.get("first_seen")

    actual_end = report.get("actual_end")
    if actual_end is None and report_type == "Early End Report":
        actual_end = event_at

    actual_start_iso = (
        "Not attended"
        if actual_start == "Not attended"
        else _offset_iso(anchor_start, actual_start)
        if isinstance(actual_start, (int, float))
        else None
    )
    actual_end_iso = _offset_iso(anchor_start, actual_end) if isinstance(actual_end, (int, float)) else None
    return_iso = _offset_iso(anchor_start, return_at) if isinstance(return_at, (int, float)) else None

    criterion = report.get("criterion")
    if criterion is None and report_type == "Final lecture summary":
        criterion = status

    negative_evidence = context.get("negative_evidence")
    neg_ctx = negative_evidence if isinstance(negative_evidence, dict) else {}
    neg_field_validated = bool(neg_ctx.get("field_validated", False))
    adverse_provisional = bool(
        (report_type == "Class Start Report" and status == "Not attended")
        or (report_type == "Early End Report" and status == "Ended early")
        or (report_type == "Final lecture summary" and criterion == "NO")
    ) and not neg_field_validated
    review_status = record.get("review_status")
    human_confirmed = review_status == ReviewStatus.CONFIRMED.value
    requires_human_review = adverse_provisional and not human_confirmed
    definitive_adverse_allowed = (not adverse_provisional) or human_confirmed
    effective_status = (
        f"PROVISIONAL (HUMAN REVIEW REQUIRED) — {status}"
        if requires_human_review
        else status
    )

    return {
        "revision": record.get("revision"),
        "report_id": record.get("report_id"),
        "session_id": record.get("session_id"),
        "lecture_id": record.get("lecture_id"),
        "source_mode": record.get("source_mode"),
        "source_id": merged.get("source_id") or merged.get("source"),
        "date": merged.get("date"),
        "timezone": merged.get("timezone"),
        "period": merged.get("period"),
        "room": merged.get("room"),
        "classroom_id": merged.get("classroom_id") or merged.get("room"),
        "subject": merged.get("subject"),
        "teacher": merged.get("teacher"),
        "scheduled_start": merged.get("scheduled_start") or merged.get("start"),
        "scheduled_end": merged.get("scheduled_end") or merged.get("end"),
        "scheduled_start_iso": anchor_start.isoformat() if anchor_start else None,
        "scheduled_end_iso": anchor_end.isoformat() if anchor_end else None,
        "scheduled_duration_seconds": duration_s,
        "scheduled_duration_minutes": duration_min,
        "report_type": report_type,
        "status": status,
        "effective_judgment_status": effective_status,
        "adverse_judgment_provisional": adverse_provisional,
        "negative_evidence_field_validated": neg_field_validated,
        "requires_human_review": requires_human_review,
        "definitive_adverse_judgment_allowed": definitive_adverse_allowed,
        "provisional_notice": (
            "Unvalidated negative-evidence/attendance rule: provisional until confirmed by human review."
            if adverse_provisional
            else None
        ),
        "start_status": report.get("start_status") or (status if report_type == "Class Start Report" else None),
        "end_status": report.get("end_status") or (status if report_type == "Early End Report" else None),
        "actual_start_seconds": actual_start if isinstance(actual_start, (int, float)) else None,
        "actual_start": actual_start_iso or actual_start,
        "minutes_late": report.get("minutes_late"),
        "actual_end_seconds": actual_end if isinstance(actual_end, (int, float)) else None,
        "actual_end": actual_end_iso or actual_end,
        "minutes_early": report.get("minutes_early"),
        "return_at_seconds": return_at,
        "return_time": return_iso or return_at,
        "present_seconds": present_s,
        "present_minutes": present_min,
        "presence_ratio": presence_ratio,
        "presence_percent": presence_pct,
        "meets_75_criterion": criterion,
        "event_at_seconds": event_at,
        "event_at_iso": _offset_iso(anchor_start, event_at),
        "confirmed_at_seconds": confirmed_at,
        "confirmed_at_iso": _offset_iso(anchor_start, confirmed_at),
        "generated_at_seconds": generated_at,
        "generated_at_iso": _offset_iso(anchor_start, generated_at),
        "when_generated_rule": _when_generated_rule(report_type, status),
        "published_at_utc": record.get("published_at_utc"),
        "review_status": review_status,
        "reviewer_note": record.get("reviewer_note"),
        "evidence": record.get("evidence", []),
    }

"""Idempotent lecture reports and a lightweight evidence review queue."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from math import isfinite
from typing import Any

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

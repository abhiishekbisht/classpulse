"""Automatic exception report persistence, human review, and PDF/CSV/JSON export."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from typing import Any
import uuid
from xml.sax.saxutils import escape

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .database import get_engine
from .models import ExceptionReport

REVIEW_STATES = {"pending_review", "confirmed", "dismissed"}
REPORT_MEASUREMENTS = {
    "scheduled_duration_seconds": "Scheduled duration (seconds)",
    "presence_seconds": "Presence (seconds)",
    "direct_presence_seconds": "Direct presence (seconds)",
    "inferred_presence_seconds": "Inferred presence (seconds)",
    "absence_seconds": "Confirmed absence (seconds)",
    "uncertain_seconds": "Uncertain (seconds)",
    "missing_footage_seconds": "Missing footage (seconds)",
    "arrival_delay_seconds": "Arrival delay (seconds)",
    "delay_beyond_grace_seconds": "Delay beyond grace (seconds)",
    "temporary_absence_seconds": "Temporary absence (seconds)",
    "final_early_departure_seconds": "Final early departure (seconds)",
}
REPORT_CONTEXT = ("policy_snapshot", "canonical_timeline", "evidence", "model_provenance")


def _uuid(val: str | uuid.UUID) -> uuid.UUID:
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


def _report_dict(row: ExceptionReport) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "lecture_occurrence_id": str(row.lecture_occurrence_id),
        "classroom_id": str(row.classroom_id) if row.classroom_id else None,
        "report_key": row.report_key,
        "report_type": row.report_type,
        "violation_code": row.violation_code,
        "room_code": row.room_code,
        "subject": row.subject,
        "assigned_faculty": row.assigned_faculty,
        "faculty_role_note": "Timetable metadata only; unreviewed model observations are provisional.",
        "scheduled_start_at": row.scheduled_start_at.isoformat(),
        "scheduled_end_at": row.scheduled_end_at.isoformat(),
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "confirmed_at": row.confirmed_at.isoformat() if row.confirmed_at else None,
        "return_at": row.return_at.isoformat() if row.return_at else None,
        "presence_ratio": row.presence_ratio,
        "presence_ratio_upper": row.presence_ratio_upper,
        "review_status": row.review_status,
        "review_note": row.review_note,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "evidence": row.evidence_json or {},
        "payload": row.payload_json or {},
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


class ExceptionReportRepository:
    def __init__(self) -> None:
        self.engine = get_engine()

    @staticmethod
    def upsert_with_session(
        db: Session,
        *,
        occurrence_id: uuid.UUID,
        classroom_id: uuid.UUID | None,
        report_key: str,
        report_type: str,
        violation_code: str,
        room_code: str,
        subject: str,
        assigned_faculty: str,
        scheduled_start_at: datetime,
        scheduled_end_at: datetime,
        observed_at: datetime | None = None,
        confirmed_at: datetime | None = None,
        return_at: datetime | None = None,
        presence_ratio: float | None = None,
        presence_ratio_upper: float | None = None,
        evidence_json: dict[str, Any] | None = None,
        payload_json: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        stmt = pg_insert(ExceptionReport).values(
            id=uuid.uuid4(),
            lecture_occurrence_id=occurrence_id,
            classroom_id=classroom_id,
            report_key=report_key,
            report_type=report_type,
            violation_code=violation_code,
            room_code=room_code,
            subject=subject,
            assigned_faculty=assigned_faculty,
            scheduled_start_at=scheduled_start_at,
            scheduled_end_at=scheduled_end_at,
            observed_at=observed_at,
            confirmed_at=confirmed_at,
            return_at=return_at,
            presence_ratio=presence_ratio,
            presence_ratio_upper=presence_ratio_upper,
            review_status="pending_review",
            evidence_json=evidence_json or {},
            payload_json=payload_json or {},
            created_at=now,
            updated_at=now,
        )
        excluded = stmt.excluded
        mutable = ("violation_code", "observed_at", "confirmed_at", "return_at", "presence_ratio",
                   "presence_ratio_upper", "evidence_json", "payload_json")
        stmt = stmt.on_conflict_do_update(
            constraint="uq_exception_reports_occ_key",
            set_={**{name: getattr(excluded, name) for name in mutable}, "updated_at": now},
            where=or_(*(getattr(ExceptionReport, name).is_distinct_from(getattr(excluded, name)) for name in mutable)),
        )
        db.execute(stmt)

    def list_reports(
        self,
        *,
        violation_code: str | None = None,
        review_status: str | None = None,
    ) -> list[dict[str, Any]]:
        with Session(self.engine) as db:
            q = select(ExceptionReport).order_by(ExceptionReport.updated_at.desc())
            if violation_code:
                q = q.where(ExceptionReport.violation_code == violation_code)
            if review_status:
                q = q.where(ExceptionReport.review_status == review_status)
            return [_report_dict(r) for r in db.scalars(q)]

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with Session(self.engine) as db:
            row = db.get(ExceptionReport, _uuid(report_id))
            return _report_dict(row) if row else None

    def review_report(self, report_id: str, review_status: str, review_note: str = "") -> dict[str, Any]:
        status = (review_status or "").strip()
        if status not in REVIEW_STATES:
            raise ValueError(f"review_status must be one of {sorted(REVIEW_STATES)}")
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            row = db.get(ExceptionReport, _uuid(report_id))
            if not row:
                raise KeyError(report_id)
            row.review_status = status
            row.review_note = (review_note or "").strip() or None
            row.reviewed_at = datetime.now(timezone.utc)
            row.updated_at = datetime.now(timezone.utc)
            db.flush()
            db.refresh(row)
            return _report_dict(row)

    def export_report(self, report_id: str, fmt: str, *, formatted: dict[str, Any] | None = None) -> tuple[bytes, str, str]:
        rep = self.get_report(report_id)
        if not rep:
            raise KeyError(report_id)
        data = formatted or rep
        ext = fmt.lower().strip()
        prefix = str(data.get("report_id") or f"exception_{rep['id'][:8]}")
        if ext == "json":
            return json.dumps(data, indent=2).encode("utf-8"), "application/json", f"{prefix}.json"
        if ext == "csv":
            buf = io.StringIO()
            fields = [
                "report_id", "report_type", "status", "lifecycle", "room_code", "subject",
                "faculty_name", "identity_verification_status", "scheduled_start", "scheduled_end",
                "actual_start", "late_minutes", "departure_at", "left_early_minutes", "returned_at",
                "review_status", "generated_at", "timezone", *REPORT_MEASUREMENTS, *REPORT_CONTEXT,
            ]
            row = {
                "report_id": data.get("report_id") or rep["id"],
                "report_type": data.get("report_type") or rep["report_type"],
                "status": data.get("status") or rep["violation_code"],
                "lifecycle": data.get("lifecycle") or "PROVISIONAL",
                "room_code": data.get("room_code") or rep.get("room_code"),
                "subject": data.get("subject") or rep.get("subject"),
                "faculty_name": data.get("faculty_name") or rep.get("assigned_faculty"),
                "identity_verification_status": data.get("identity_verification_status") or "UNVERIFIED_ROLE_INFERENCE_ONLY",
                "scheduled_start": data.get("scheduled_start") or rep.get("scheduled_start_at"),
                "scheduled_end": data.get("scheduled_end") or rep.get("scheduled_end_at"),
                "actual_start": data.get("actual_start", rep.get("observed_at")
                                         if rep["report_type"] == "Class Start Report" else None),
                "late_minutes": data.get("late_minutes"),
                "departure_at": data.get("departure_at", rep.get("observed_at")
                                         if rep["report_type"] == "Early End Report" else None),
                "left_early_minutes": data.get("left_early_minutes"),
                "returned_at": data.get("returned_at") or rep.get("return_at"),
                "review_status": rep.get("review_status"),
                "generated_at": data.get("generated_at") or rep.get("updated_at"),
                "timezone": data.get("timezone"),
            }
            row.update({field: data.get(field) for field in REPORT_MEASUREMENTS})
            row.update({field: json.dumps(data[field], ensure_ascii=False)
                        for field in REPORT_CONTEXT if data.get(field) is not None})
            for field in ("room_code", "subject", "faculty_name"):
                value = row[field]
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    row[field] = "'" + value
            writer = csv.DictWriter(buf, fieldnames=fields)
            writer.writeheader()
            writer.writerow(row)
            return buf.getvalue().encode("utf-8"), "text/csv", f"{prefix}.csv"
        if ext == "pdf":
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

            buf = io.BytesIO()
            styles = getSampleStyleSheet()
            story = []
            def p(text: str, style: str = "BodyText") -> None:
                story.append(Paragraph(escape(str(text)), styles[style]))
                story.append(Spacer(1, 7))

            p(f"ClassPulse — {data.get('report_type') or rep['report_type']}", "Title")
            p(f"Report ID: {prefix} | Status: {data.get('status') or rep['violation_code']} | Lifecycle: {data.get('lifecycle', 'PROVISIONAL')} | Review: {rep['review_status']}")
            p("Class & Timetable Metadata (Scheduled teacher is timetable metadata only; role inferred from video)", "Heading2")
            for k in ("room_code", "subject", "faculty_name", "timezone", "scheduled_start", "scheduled_end", "actual_start", "late_minutes", "departure_at", "left_early_minutes", "returned_at"):
                val = data.get(k) if k in data else rep.get(k)
                if val is not None:
                    p(f"{k}: {val}")
            if any(data.get(key) is not None for key in REPORT_MEASUREMENTS):
                p("Canonical Measurements", "Heading2")
                for key, label in REPORT_MEASUREMENTS.items():
                    if data.get(key) is not None:
                        p(f"{label}: {data[key]}")
            if data.get("canonical_timeline"):
                p("Canonical Timeline Intervals", "Heading2")
                for seg in data["canonical_timeline"]:
                    p(f"[{seg.get('start')}s - {seg.get('end')}s] {seg.get('state')}")
            if data.get("policy_snapshot"):
                p("Policy Snapshot", "Heading2")
                p(json.dumps(data["policy_snapshot"]))
            p("Evidence & Coverage", "Heading2")
            ev_list = data.get("evidence") or []
            if isinstance(ev_list, list) and ev_list:
                for ev in ev_list:
                    if isinstance(ev, dict):
                        p(f"{ev.get('label')} | time={ev.get('time')} | teacher_conf={ev.get('teacher_confidence')} | person_conf={ev.get('person_confidence')}")
            elif isinstance(ev_list, dict) and ev_list:
                p(json.dumps(ev_list))
            else:
                p("Evidence unavailable (no captured frames attached).")
            if data.get("model_provenance"):
                p(f"Model provenance: {json.dumps(data['model_provenance'])}")
            p("Limitations & Human Review", "Heading2")
            p("Identity: UNVERIFIED_ROLE_INFERENCE_ONLY. Unknown/missing footage intervals are not counted as confirmed absence.")
            p(f"Review Status: {rep['review_status']} | Note: {rep.get('review_note') or 'None'}")
            SimpleDocTemplate(buf).build(story)
            return buf.getvalue(), "application/pdf", f"{prefix}.pdf"
        raise ValueError("Unsupported format; use json, csv, or pdf.")

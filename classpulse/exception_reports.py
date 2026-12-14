"""Automatic exception report persistence, human review, and PDF/CSV/JSON export."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
from typing import Any
import uuid
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .database import get_engine
from .models import ExceptionReport

REVIEW_STATES = {"pending_review", "confirmed", "dismissed"}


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
        stmt = stmt.on_conflict_do_update(
            constraint="uq_exception_reports_occ_key",
            set_={
                "observed_at": stmt.excluded.observed_at,
                "confirmed_at": stmt.excluded.confirmed_at,
                "return_at": stmt.excluded.return_at,
                "presence_ratio": stmt.excluded.presence_ratio,
                "presence_ratio_upper": stmt.excluded.presence_ratio_upper,
                "evidence_json": stmt.excluded.evidence_json,
                "payload_json": stmt.excluded.payload_json,
                "updated_at": now,
            },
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

    def export_report(self, report_id: str, fmt: str) -> tuple[bytes, str, str]:
        rep = self.get_report(report_id)
        if not rep:
            raise KeyError(report_id)
        ext = fmt.lower().strip()
        if ext == "json":
            return json.dumps(rep, indent=2).encode("utf-8"), "application/json", f"exception_{rep['id'][:8]}.json"
        if ext == "csv":
            buf = io.StringIO()
            fields = [
                "id", "report_type", "violation_code", "room_code", "subject", "assigned_faculty",
                "scheduled_start_at", "scheduled_end_at", "observed_at", "confirmed_at", "return_at",
                "presence_ratio", "presence_ratio_upper", "review_status", "review_note",
            ]
            writer = csv.DictWriter(buf, fieldnames=fields)
            writer.writeheader()
            writer.writerow({k: rep.get(k) for k in fields})
            return buf.getvalue().encode("utf-8"), "text/csv", f"exception_{rep['id'][:8]}.csv"
        if ext == "pdf":
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

            buf = io.BytesIO()
            styles = getSampleStyleSheet()
            story = []
            def p(text: str, style: str = "BodyText") -> None:
                story.append(Paragraph(escape(str(text)), styles[style]))
                story.append(Spacer(1, 7))

            p(f"ClassPulse — {rep['report_type']}", "Title")
            p(f"Report ID: {rep['id']} | Violation: {rep['violation_code']} | Review: {rep['review_status']}")
            p("Lecture & Classroom Metadata (Faculty is timetable metadata only)", "Heading2")
            for k in ("room_code", "subject", "assigned_faculty", "scheduled_start_at", "scheduled_end_at", "observed_at", "confirmed_at", "return_at", "presence_ratio", "presence_ratio_upper"):
                p(f"{k}: {rep.get(k)}")
            p("Timestamped Evidence", "Heading2")
            p(json.dumps(rep.get("evidence") or {}, indent=2))
            p("Human Review", "Heading2")
            p(f"Status: {rep['review_status']} | Note: {rep.get('review_note') or 'None'}")
            SimpleDocTemplate(buf).build(story)
            return buf.getvalue(), "application/pdf", f"exception_{rep['id'][:8]}.pdf"
        raise ValueError("Unsupported format; use json, csv, or pdf.")

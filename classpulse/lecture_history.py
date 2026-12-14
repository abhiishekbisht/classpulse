"""Lecture history, consolidated daily PDF/CSV reporting, and in-app exception/camera notifications."""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import io
from typing import Any
import uuid
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_engine
from .exception_reports import _report_dict
from .models import Classroom, ExceptionReport, LectureEvent, LectureOccurrence
from .punctuality import _event_dict


def _uuid(val: str | uuid.UUID) -> uuid.UUID:
    return val if isinstance(val, uuid.UUID) else uuid.UUID(str(val))


def _classify_occurrence(occ: LectureOccurrence, exceptions: list[dict[str, Any]], now: datetime) -> tuple[str, str]:
    if occ.lecture_status in {"unattended_cutoff"}:
        bucket = "missed"
    elif occ.lecture_status in {"no_data", "uncertain_role"}:
        bucket = "uncertain"
    elif now < occ.scheduled_start_at:
        bucket = "upcoming"
    elif occ.scheduled_start_at <= now < occ.scheduled_end_at:
        bucket = "active"
    else:
        bucket = "completed"

    if exceptions:
        badge = "Provisional violation"
    elif occ.lecture_status in {"no_data", "uncertain_role", "scheduled", "awaiting_arrival"} or occ.criterion_75_status == "PENDING / UNCERTAIN":
        badge = "Insufficient evidence"
    else:
        badge = "Normal lecture"
    return bucket, badge


class LectureHistoryRepository:
    def __init__(self) -> None:
        self.engine = get_engine()

    def list_history(
        self,
        *,
        date_str: str | None = None,
        classroom_id: str | None = None,
        faculty: str | None = None,
        status: str | None = None,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        ref_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        target_date = date.fromisoformat(date_str) if date_str else None
        cid = _uuid(classroom_id) if classroom_id else None
        fac_q = (faculty or "").strip().lower()
        stat_q = (status or "").strip().lower()

        with Session(self.engine) as db:
            rooms = {r.id: r for r in db.scalars(select(Classroom))}
            q = select(LectureOccurrence).order_by(LectureOccurrence.scheduled_start_at.desc())
            if target_date is not None:
                q = q.where(LectureOccurrence.occurrence_date == target_date)
            if cid is not None:
                q = q.where(LectureOccurrence.classroom_id == cid)
            occurrences = list(db.scalars(q))

            all_events = list(db.scalars(select(LectureEvent).order_by(LectureEvent.event_at.asc())))
            events_by_occ: dict[uuid.UUID, list[dict[str, Any]]] = {}
            for ev in all_events:
                events_by_occ.setdefault(ev.lecture_occurrence_id, []).append(_event_dict(ev))

            all_reps = list(db.scalars(select(ExceptionReport).order_by(ExceptionReport.created_at.asc())))
            reps_by_occ: dict[uuid.UUID, list[dict[str, Any]]] = {}
            for rep in all_reps:
                reps_by_occ.setdefault(rep.lecture_occurrence_id, []).append(_report_dict(rep))

            results: list[dict[str, Any]] = []
            for occ in occurrences:
                if fac_q and fac_q not in (occ.assigned_faculty or "").lower():
                    continue
                room = rooms.get(occ.classroom_id)
                occ_events = events_by_occ.get(occ.id, [])
                occ_reps = reps_by_occ.get(occ.id, [])
                bucket, badge = _classify_occurrence(occ, occ_reps, ref_now)
                if stat_q and stat_q not in {bucket, (occ.lecture_status or "").lower()}:
                    continue

                dep_ret = [e for e in occ_events if e["event_type"] in {"departure", "return", "early_end"}]
                results.append(
                    {
                        "occurrence_id": str(occ.id),
                        "classroom_id": str(occ.classroom_id),
                        "room_code": room.room_code if room else "Unknown",
                        "department": room.department if room else None,
                        "subject": occ.subject,
                        "assigned_faculty": occ.assigned_faculty,
                        "faculty_role_note": "Timetable metadata only; not model-verified identity.",
                        "occurrence_date": occ.occurrence_date.isoformat(),
                        "timezone": occ.timezone,
                        "scheduled_start_at": occ.scheduled_start_at.isoformat(),
                        "scheduled_end_at": occ.scheduled_end_at.isoformat(),
                        "history_status": bucket,
                        "lecture_status": occ.lecture_status,
                        "assessment_badge": badge,
                        "first_observed_at": occ.first_observed_at.isoformat() if occ.first_observed_at else None,
                        "role_confirmed_at": occ.role_confirmed_at.isoformat() if occ.role_confirmed_at else None,
                        "subsequent_arrival_at": occ.subsequent_arrival_at.isoformat() if occ.subsequent_arrival_at else None,
                        "final_departure_at": occ.final_departure_at.isoformat() if occ.final_departure_at else None,
                        "delay_seconds": occ.delay_seconds,
                        "present_seconds": round(float(occ.present_seconds or 0.0), 2),
                        "absent_seconds": round(float(occ.absent_seconds or 0.0), 2),
                        "uncertain_seconds": round(float(occ.uncertain_seconds or 0.0), 2),
                        "no_data_seconds": round(float(occ.no_data_seconds or 0.0), 2),
                        "presence_ratio": occ.presence_ratio,
                        "presence_ratio_upper": occ.presence_ratio_upper,
                        "criterion_75_status": occ.criterion_75_status,
                        "early_end_status": occ.early_end_status,
                        "departure_return_events": dep_ret,
                        "exception_reports": occ_reps,
                    }
                )
            return results

    def export_consolidated(
        self,
        fmt: str,
        *,
        date_str: str | None = None,
        classroom_id: str | None = None,
        faculty: str | None = None,
        status: str | None = None,
    ) -> tuple[bytes, str, str]:
        rows = self.list_history(date_str=date_str, classroom_id=classroom_id, faculty=faculty, status=status)
        ext = fmt.lower().strip()
        tag = date_str or "all"
        if ext == "csv":
            buf = io.StringIO()
            fields = [
                "occurrence_id", "occurrence_date", "room_code", "subject", "assigned_faculty",
                "history_status", "lecture_status", "assessment_badge", "scheduled_start_at", "scheduled_end_at",
                "first_observed_at", "role_confirmed_at", "present_seconds", "presence_ratio",
                "presence_ratio_upper", "criterion_75_status", "exception_count",
            ]
            writer = csv.DictWriter(buf, fieldnames=fields)
            writer.writeheader()
            for r in rows:
                writer.writerow({
                    **{k: r.get(k) for k in fields if k != "exception_count"},
                    "exception_count": len(r.get("exception_reports") or []),
                })
            return buf.getvalue().encode("utf-8"), "text/csv", f"lecture_history_{tag}.csv"
        if ext == "pdf":
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

            buf = io.BytesIO()
            styles = getSampleStyleSheet()
            story = []

            def p(text: str, style: str = "BodyText") -> None:
                story.append(Paragraph(escape(str(text)), styles[style]))
                story.append(Spacer(1, 6))

            p(f"ClassPulse — Consolidated Lecture History ({tag})", "Title")
            p(f"Total occurrences: {len(rows)} | Generated: {datetime.now(timezone.utc).isoformat()}")
            p("Note: Assigned faculty is timetable metadata only. Camera failures and uncertain observations are separated from violations.")
            for r in rows:
                p(f"{r['occurrence_date']} · {r['room_code']} · {r['subject']} ({r['assigned_faculty']})", "Heading2")
                p(f"Outcome: {r['history_status']} / {r['assessment_badge']} | Lecture status: {r['lecture_status']}")
                p(f"Scheduled: {r['scheduled_start_at']} -> {r['scheduled_end_at']}")
                p(f"Observed arrival: {r['first_observed_at']} | Confirmed: {r['role_confirmed_at']} | Presence: {r['present_seconds']}s | Ratio: {r['presence_ratio']}..{r['presence_ratio_upper']} ({r['criterion_75_status']})")
                ex_list = r.get("exception_reports") or []
                if ex_list:
                    p("Exceptions: " + ", ".join(f"{e['violation_code']} ({e['review_status']})" for e in ex_list))
            SimpleDocTemplate(buf).build(story)
            return buf.getvalue(), "application/pdf", f"lecture_history_{tag}.pdf"
        raise ValueError("Unsupported format; use csv or pdf.")

    def list_notifications(self, limit: int = 15) -> list[dict[str, Any]]:
        with Session(self.engine) as db:
            reps = list(
                db.scalars(
                    select(ExceptionReport)
                    .where(ExceptionReport.review_status == "pending_review")
                    .order_by(ExceptionReport.updated_at.desc())
                    .limit(limit)
                )
            )
            cam_errs = list(
                db.scalars(
                    select(LectureEvent)
                    .where(LectureEvent.event_type == "camera_no_data")
                    .order_by(LectureEvent.event_at.desc())
                    .limit(limit)
                )
            )
            rooms = {r.id: r.room_code for r in db.scalars(select(Classroom))}
            occs = {o.id: o for o in db.scalars(select(LectureOccurrence))}
            notes: list[dict[str, Any]] = []
            for rep in reps:
                notes.append({
                    "kind": "exception",
                    "id": str(rep.id),
                    "title": f"{rep.report_type}: {rep.violation_code.replace('_', ' ')}",
                    "detail": f"{rep.room_code} · {rep.subject} ({rep.assigned_faculty})",
                    "at": (rep.updated_at or rep.created_at).isoformat(),
                })
            for ev in cam_errs:
                occ = occs.get(ev.lecture_occurrence_id)
                rc = rooms.get(occ.classroom_id) if occ else "Camera"
                notes.append({
                    "kind": "camera_failure",
                    "id": str(ev.id),
                    "title": "Camera no-data / interruption",
                    "detail": f"{rc} · {occ.subject if occ else ''} — {ev.detail or ''}",
                    "at": ev.event_at.isoformat(),
                })
            notes.sort(key=lambda x: x["at"], reverse=True)
            return notes[:limit]

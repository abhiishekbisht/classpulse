"""Exception reports, human review, lecture history, consolidated exports, and notifications."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..auth import AuthContext, record_audit, require_admin

from ..exception_reports import ExceptionReportRepository
from ..lecture_history import LectureHistoryRepository

router = APIRouter(dependencies=[Depends(require_admin)])


class ExceptionReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(pending_review|confirmed|dismissed)$")
    review_note: str = ""


@router.get("/api/exception-reports")
def list_exception_reports(violation_code: str | None = None, review_status: str | None = None):
    return {
        "reports": ExceptionReportRepository().list_reports(
            violation_code=violation_code or None,
            review_status=review_status or None,
        )
    }


@router.get("/api/exception-reports/{report_id}")
def get_exception_report(report_id: str):
    rep = ExceptionReportRepository().get_report(report_id)
    if not rep:
        raise HTTPException(404, "Exception report not found")
    return rep


@router.post("/api/exception-reports/{report_id}/review")
def review_exception_report(
    report_id: str,
    request: ExceptionReviewRequest,
    auth: AuthContext = Depends(require_admin),
):
    try:
        updated = ExceptionReportRepository().review_report(
            report_id, request.review_status, request.review_note
        )
        record_audit(
            "report_reviewed",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="exception_report",
            resource_id=report_id,
            detail={"review_status": request.review_status},
        )
        return updated
    except KeyError as exc:
        raise HTTPException(404, "Exception report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/exception-reports/{report_id}/download.{extension}")
def download_exception_report(report_id: str, extension: str):
    try:
        payload, media_type, filename = ExceptionReportRepository().export_report(report_id, extension)
    except KeyError as exc:
        raise HTTPException(404, "Exception report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/lecture-history")
def list_lecture_history(
    date: str | None = None,
    classroom_id: str | None = None,
    faculty: str | None = None,
    status: str | None = None,
):
    try:
        return {
            "lectures": LectureHistoryRepository().list_history(
                date_str=date or None,
                classroom_id=classroom_id or None,
                faculty=faculty or None,
                status=status or None,
            )
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/lecture-history/consolidated.{extension}")
def download_consolidated_history(
    extension: str,
    date: str | None = None,
    classroom_id: str | None = None,
    faculty: str | None = None,
    status: str | None = None,
):
    try:
        payload, media_type, filename = LectureHistoryRepository().export_consolidated(
            extension,
            date_str=date or None,
            classroom_id=classroom_id or None,
            faculty=faculty or None,
            status=status or None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/notifications")
def list_notifications():
    return {"notifications": LectureHistoryRepository().list_notifications()}


def _format_class_start(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    sched = str(r.get("scheduled_start_at") or "")
    date_tag = sched[:10].replace("-", "") if len(sched) >= 10 else "00000000"
    delay_sec = ev.get("delay_seconds") if ev.get("delay_seconds") is not None else payload.get("delay_seconds")
    late_min = round(float(delay_sec) / 60.0, 1) if delay_sec is not None else None
    is_unattended = r.get("violation_code") == "unattended_lecture"
    return {
        "id": r["id"],
        "report_id": f"CSR-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}",
        "report_type": "class_start",
        "room_code": r.get("room_code"),
        "subject": r.get("subject"),
        "faculty_name": r.get("assigned_faculty"),
        "scheduled_start": r.get("scheduled_start_at"),
        "actual_start": "Not attended" if is_unattended and not r.get("return_at") else r.get("observed_at"),
        "late_minutes": None if is_unattended else late_min,
        "status": payload.get("status") or ("Not attended" if is_unattended else "Late start"),
        "confirmed_at": r.get("confirmed_at"),
        "evidence_frame_url": ev.get("evidence_frame_url"),
        "review_status": r.get("review_status"),
        "lecture_occurrence_id": r.get("lecture_occurrence_id"),
    }


def _format_early_end(r: dict) -> dict:
    payload = r.get("payload") or {}
    ev = r.get("evidence") or {}
    sched = str(r.get("scheduled_end_at") or "")
    date_tag = sched[:10].replace("-", "") if len(sched) >= 10 else "00000000"
    return {
        "id": r["id"],
        "report_id": f"EER-{date_tag}-{r.get('room_code', 'ROOM')}-{str(r['id'])[:4]}",
        "report_type": "early_end",
        "room_code": r.get("room_code"),
        "subject": r.get("subject"),
        "faculty_name": r.get("assigned_faculty"),
        "scheduled_end": r.get("scheduled_end_at"),
        "departure_at": r.get("observed_at"),
        "left_early_minutes": payload.get("minutes_early"),
        "returned_at": r.get("return_at"),
        "ended_early": r.get("return_at") is None,
        "status": payload.get("status") or ("Ended early" if r.get("return_at") is None else "Early departure (returned)"),
        "confirmed_at": r.get("confirmed_at"),
        "evidence_frame_url": ev.get("evidence_frame_url"),
        "review_status": r.get("review_status"),
        "lecture_occurrence_id": r.get("lecture_occurrence_id"),
    }


def _filter_formatted(items: list[dict], date: str | None, classroom: str | None, faculty: str | None) -> list[dict]:
    out = items
    if date:
        out = [x for x in out if str(x.get("scheduled_start") or x.get("scheduled_end") or "").startswith(date)]
    if classroom:
        c = classroom.strip().lower()
        out = [x for x in out if c in str(x.get("room_code") or "").lower()]
    if faculty:
        f = faculty.strip().lower()
        out = [x for x in out if f in str(x.get("faculty_name") or "").lower()]
    return out


@router.get("/api/reports/class-start")
def list_class_start_reports(date: str | None = None, classroom: str | None = None, faculty: str | None = None):
    rows = ExceptionReportRepository().list_reports()
    items = [_format_class_start(r) for r in rows if r.get("report_type") == "Class Start Report" or r.get("violation_code") in {"late_start", "unattended_lecture"}]
    return {"reports": _filter_formatted(items, date, classroom, faculty)}


@router.get("/api/reports/class-start/{report_id}")
def get_class_start_report(report_id: str):
    try:
        row = ExceptionReportRepository().get_report(report_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not row:
        raise HTTPException(404, "Class Start Report not found")
    return _format_class_start(row)


@router.get("/api/reports/early-end")
def list_early_end_reports(date: str | None = None, classroom: str | None = None, faculty: str | None = None):
    rows = ExceptionReportRepository().list_reports()
    items = [_format_early_end(r) for r in rows if r.get("report_type") == "Early End Report" or r.get("violation_code") == "early_departure"]
    return {"reports": _filter_formatted(items, date, classroom, faculty)}


@router.get("/api/reports/early-end/{report_id}")
def get_early_end_report(report_id: str):
    try:
        row = ExceptionReportRepository().get_report(report_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not row:
        raise HTTPException(404, "Early End Report not found")
    return _format_early_end(row)


@router.get("/api/reports/{report_type}/{report_id}/export")
def export_typed_report(report_type: str, report_id: str, format: str = "pdf"):
    if report_type not in {"class-start", "early-end"}:
        raise HTTPException(404, "Unsupported report type")
    try:
        payload, media_type, filename = ExceptionReportRepository().export_report(report_id, format)
    except KeyError as exc:
        raise HTTPException(404, "Report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

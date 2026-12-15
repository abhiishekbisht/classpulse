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

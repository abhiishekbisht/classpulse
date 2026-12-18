"""Timetable schedule/occurrence CRUD, punctuality status, and bulk import routes."""
from __future__ import annotations

import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..auth import AuthContext, record_audit, require_admin, require_recent_auth, require_super_admin

from ..bulk_import import (
    TIMETABLE_TEMPLATE_HEADERS,
    TIMETABLE_TEMPLATE_SAMPLE,
    build_csv_bytes,
    build_xlsx_bytes,
    commit_timetable_import,
    preview_timetable_import,
)
from ..classroom_timetable import TimetableRepository
from ..core.config import ROOT, load_classpulse_config
from ..monitoring_policy import MonitoringPolicy, policy_revisions, update_policy

router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/api/timetable/policy")
def get_monitoring_policy():
    revisions = policy_revisions(ROOT)
    if revisions:
        return revisions[-1]
    return {"revision": 0, "policy": MonitoringPolicy.from_legacy_config(load_classpulse_config()).model_dump()}


@router.put("/api/timetable/policy")
def put_monitoring_policy(policy: MonitoringPolicy, auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    return update_policy(ROOT, policy, auth.user.admin_id)


def _punctuality():
    from .. import server
    return server.punctuality_engine


class ScheduleCreateRequest(BaseModel):
    classroom_id: str
    subject: str
    assigned_faculty: str
    schedule_kind: str = Field(default="dated", pattern="^(dated|recurring)$")
    schedule_date: str | None = None
    effective_from: str | None = None
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: str
    end_time: str
    timezone: str = "Asia/Kolkata"


class OccurrenceCreateRequest(BaseModel):
    schedule_id: str
    occurrence_date: str


class OccurrenceAssignmentRequest(BaseModel):
    cancelled: bool = False
    substitute: str | None = Field(default=None, min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=500)


@router.get("/api/timetable/schedules")
def list_schedules(classroom_id: str | None = None):
    try:
        return {"schedules": TimetableRepository().list_schedules(classroom_id)}
    except ValueError as exc:
        raise HTTPException(422, "Invalid classroom ID") from exc


@router.post("/api/timetable/schedules", status_code=201)
def create_schedule(request: ScheduleCreateRequest):
    try:
        return TimetableRepository().create_schedule(
            classroom_id=request.classroom_id,
            subject=request.subject,
            assigned_faculty=request.assigned_faculty,
            schedule_kind=request.schedule_kind,
            schedule_date=request.schedule_date,
            effective_from=request.effective_from,
            day_of_week=request.day_of_week,
            start_time=request.start_time,
            end_time=request.end_time,
            timezone_name=request.timezone,
        )
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc
    except ValueError as exc:
        code = 409 if "overlapping" in str(exc).lower() else 422
        raise HTTPException(code, str(exc)) from exc


@router.delete("/api/timetable/schedules/{schedule_id}")
def delete_schedule(schedule_id: str, auth: AuthContext = Depends(require_admin)):
    try:
        TimetableRepository().delete_schedule(schedule_id)
        record_audit(
            "schedule_deleted",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="timetable_schedule",
            resource_id=schedule_id,
        )
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Schedule not found") from exc


@router.get("/api/timetable/occurrences")
def list_occurrences(classroom_id: str | None = None):
    try:
        return {"occurrences": TimetableRepository().list_occurrences(classroom_id)}
    except ValueError as exc:
        raise HTTPException(422, "Invalid classroom ID") from exc


@router.post("/api/timetable/occurrences", status_code=201)
def create_occurrence(request: OccurrenceCreateRequest):
    try:
        return TimetableRepository().create_occurrence_from_schedule(request.schedule_id, request.occurrence_date)
    except KeyError as exc:
        raise HTTPException(404, "Schedule or classroom not found") from exc
    except ValueError as exc:
        code = 409 if "overlapping" in str(exc).lower() else 422
        raise HTTPException(code, str(exc)) from exc


@router.delete("/api/timetable/occurrences/{occurrence_id}")
def delete_occurrence(occurrence_id: str, auth: AuthContext = Depends(require_admin)):
    try:
        TimetableRepository().delete_occurrence(occurrence_id)
        record_audit(
            "occurrence_deleted",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="lecture_occurrence",
            resource_id=occurrence_id,
        )
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Lecture occurrence not found") from exc


@router.get("/api/timetable/occurrences/{occurrence_id}/status")
def occurrence_status(occurrence_id: str):
    st = _punctuality().get_occurrence_status(occurrence_id)
    if not st:
        raise HTTPException(404, "Lecture occurrence not found")
    return st


@router.put("/api/timetable/occurrences/{occurrence_id}/assignment")
def update_occurrence_assignment(occurrence_id: str, body: OccurrenceAssignmentRequest,
                                 auth: AuthContext = Depends(require_admin)):
    reason, substitute = body.reason.strip(), (body.substitute or "").strip()
    if not reason or body.cancelled == bool(substitute):
        raise HTTPException(422, "Provide a reason and choose cancellation or substitution")
    try:
        return TimetableRepository().reschedule_assignment(
            occurrence_id, cancelled=body.cancelled, substitute=substitute or None, reason=reason,
            actor=auth.user.admin_id,
        )
    except KeyError as exc:
        raise HTTPException(404, "Lecture occurrence not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/api/timetable/occurrences/{occurrence_id}/finalize")
def finalize_occurrence(occurrence_id: str):
    try:
        return _punctuality().finalize_occurrence(occurrence_id)
    except KeyError as exc:
        raise HTTPException(404, "Lecture occurrence not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/api/timetable/import/template.{extension}")
def timetable_import_template(extension: str):
    ext = extension.lower().strip()
    if ext == "csv":
        data = build_csv_bytes(TIMETABLE_TEMPLATE_HEADERS, TIMETABLE_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="timetable_template.csv"'})
    if ext == "xlsx":
        data = build_xlsx_bytes(TIMETABLE_TEMPLATE_HEADERS, TIMETABLE_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="timetable_template.xlsx"'})
    raise HTTPException(404, "Unsupported template format")


@router.post("/api/timetable/import/preview")
async def preview_timetable_upload(
    file: UploadFile = File(...),
    default_room_code: str = Form(""),
    default_timezone: str = Form("Asia/Kolkata"),
    column_map: str = Form(""),
):
    try:
        cmap = json.loads(column_map) if column_map.strip() else None
        return preview_timetable_import(
            file.filename or "upload.csv",
            await file.read(),
            column_map=cmap,
            default_room_code=default_room_code.strip() or None,
            default_timezone=default_timezone.strip() or "Asia/Kolkata",
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/timetable/import/confirm")
async def confirm_timetable_upload(
    file: UploadFile = File(...),
    default_room_code: str = Form(""),
    default_timezone: str = Form("Asia/Kolkata"),
    column_map: str = Form(""),
):
    try:
        cmap = json.loads(column_map) if column_map.strip() else None
        return commit_timetable_import(
            file.filename or "upload.csv",
            await file.read(),
            column_map=cmap,
            default_room_code=default_room_code.strip() or None,
            default_timezone=default_timezone.strip() or "Asia/Kolkata",
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

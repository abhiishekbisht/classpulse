"""Classroom CRUD, zone calibration, and spreadsheet bulk import routes."""
from __future__ import annotations

import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from ..auth import AuthContext, record_audit, require_admin

from ..bulk_import import (
    CLASSROOM_TEMPLATE_HEADERS,
    CLASSROOM_TEMPLATE_SAMPLE,
    build_csv_bytes,
    build_xlsx_bytes,
    commit_classroom_import,
    preview_classroom_import,
)
from ..classroom_timetable import ClassroomRepository

router = APIRouter(dependencies=[Depends(require_admin)])


class ClassroomCreateRequest(BaseModel):
    room_code: str
    department: str
    camera_label: str | None = None
    camera_stream_url: str | None = None
    camera_credential_ref: str | None = None


class ClassroomUpdateRequest(BaseModel):
    room_code: str | None = None
    department: str | None = None
    camera_label: str | None = None
    camera_stream_url: str | None = None
    camera_credential_ref: str | None = None


@router.get("/api/classrooms")
def list_classrooms():
    return {"classrooms": ClassroomRepository().list_classrooms()}


@router.post("/api/classrooms", status_code=201)
def create_classroom(request: ClassroomCreateRequest):
    try:
        return ClassroomRepository().create_classroom(
            room_code=request.room_code,
            department=request.department,
            camera_label=request.camera_label,
            camera_stream_url=request.camera_stream_url,
            camera_credential_ref=request.camera_credential_ref,
        )
    except ValueError as exc:
        code = 409 if "already exists" in str(exc).lower() else 422
        raise HTTPException(code, str(exc)) from exc


@router.put("/api/classrooms/{classroom_id}")
def update_classroom(classroom_id: str, request: ClassroomUpdateRequest):
    try:
        return ClassroomRepository().update_classroom(
            classroom_id,
            room_code=request.room_code,
            department=request.department,
            camera_label=request.camera_label,
            camera_stream_url=request.camera_stream_url,
            camera_credential_ref=request.camera_credential_ref,
        )
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc
    except ValueError as exc:
        code = 409 if "already exists" in str(exc).lower() else 422
        raise HTTPException(code, str(exc)) from exc


@router.delete("/api/classrooms/{classroom_id}")
def delete_classroom(classroom_id: str, auth: AuthContext = Depends(require_admin)):
    try:
        ClassroomRepository().delete_classroom(classroom_id)
        record_audit(
            "classroom_deleted",
            "success",
            actor_admin_id=auth.user.admin_id,
            resource_type="classroom",
            resource_id=classroom_id,
        )
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc


@router.put("/api/classrooms/{classroom_id}/calibration")
def save_classroom_calibration(classroom_id: str, calibration: dict):
    try:
        return ClassroomRepository().save_calibration(classroom_id, calibration)
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/api/classrooms/import/template.{extension}")
def classroom_import_template(extension: str):
    ext = extension.lower().strip()
    if ext == "csv":
        data = build_csv_bytes(CLASSROOM_TEMPLATE_HEADERS, CLASSROOM_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="classrooms_template.csv"'})
    if ext == "xlsx":
        data = build_xlsx_bytes(CLASSROOM_TEMPLATE_HEADERS, CLASSROOM_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="classrooms_template.xlsx"'})
    raise HTTPException(404, "Unsupported template format")


@router.post("/api/classrooms/import/preview")
async def preview_classrooms_upload(file: UploadFile = File(...), column_map: str = Form("")):
    try:
        cmap = json.loads(column_map) if column_map.strip() else None
        return preview_classroom_import(file.filename or "upload.csv", await file.read(), column_map=cmap)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/classrooms/import/confirm")
async def confirm_classrooms_upload(
    file: UploadFile = File(...),
    allow_updates: bool = Form(False),
    column_map: str = Form(""),
):
    try:
        cmap = json.loads(column_map) if column_map.strip() else None
        return commit_classroom_import(file.filename or "upload.csv", await file.read(), allow_updates=allow_updates, column_map=cmap)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

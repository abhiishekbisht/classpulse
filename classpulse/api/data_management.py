"""Super-admin Data & Storage Management API endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import AuthContext, require_recent_auth, require_super_admin
from ..data_management import (
    cleanup_temp_files,
    create_backup,
    execute_factory_reset,
    execute_selective_reset,
    list_backups,
    preview_selective_reset,
    storage_overview,
)

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_super_admin)])


class SelectiveResetRequest(BaseModel):
    scopes: list[str] = Field(default_factory=list)


class FactoryResetRequest(BaseModel):
    confirmation: str


@router.get("/storage")
def get_storage_overview():
    return storage_overview()


@router.get("/backups")
def get_backups():
    return {"backups": list_backups()}


@router.post("/backups")
def post_create_backup(auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    try:
        return {"backup": create_backup(actor_id=str(auth.user.id))}
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/storage/cleanup-temp")
def post_cleanup_temp(dry_run: bool = True):
    return cleanup_temp_files(dry_run=dry_run)


@router.post("/storage/selective-reset/preview")
def post_selective_reset_preview(body: SelectiveResetRequest):
    try:
        return preview_selective_reset(body.scopes)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/storage/selective-reset")
def post_selective_reset(body: SelectiveResetRequest, auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    try:
        return execute_selective_reset(body.scopes, actor_id=str(auth.user.id))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/storage/factory-reset")
def post_factory_reset(body: FactoryResetRequest, auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    try:
        return execute_factory_reset(body.confirmation, actor_id=str(auth.user.id))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

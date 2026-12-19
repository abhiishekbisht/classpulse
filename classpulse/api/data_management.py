"""Super-admin Data & Storage Management API endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import AuthContext, require_recent_auth, require_super_admin
from ..data_management import (
    cleanup_temp_files,
    clear_all_analysis_data,
    create_backup,
    execute_factory_reset,
    execute_selective_reset,
    list_backups,
    preview_selective_reset,
    retention_cleanup,
    storage_overview,
)

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_super_admin)])


class SelectiveResetRequest(BaseModel):
    scopes: list[str] = Field(default_factory=list)


class FactoryResetRequest(BaseModel):
    confirmation: str


class RetentionRequest(BaseModel):
    observation_days: int = Field(default=30, ge=1, le=3650)
    artifact_days: int = Field(default=90, ge=1, le=3650)
    dry_run: bool = True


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
def post_cleanup_temp(dry_run: bool = True, auth: AuthContext = Depends(require_super_admin)):
    if not dry_run:
        require_recent_auth(auth)
    return cleanup_temp_files(dry_run=dry_run, actor_id=auth.user.admin_id)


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
        return execute_selective_reset(body.scopes, actor_id=auth.user.admin_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/storage/factory-reset")
def post_factory_reset(body: FactoryResetRequest, auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    try:
        return execute_factory_reset(body.confirmation, actor_id=auth.user.admin_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/storage/clear-analysis-data")
def post_clear_analysis_data(body: FactoryResetRequest, auth: AuthContext = Depends(require_super_admin)):
    require_recent_auth(auth)
    try:
        return clear_all_analysis_data(body.confirmation, actor_id=auth.user.admin_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/storage/retention")
def post_retention_cleanup(body: RetentionRequest, auth: AuthContext = Depends(require_super_admin)):
    if not body.dry_run:
        require_recent_auth(auth)
    try:
        return retention_cleanup(
            observation_days=body.observation_days,
            artifact_days=body.artifact_days,
            dry_run=body.dry_run,
            actor_id=auth.user.admin_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc

"""Jinja2 page routes and lightweight Vanilla JS static asset serving."""
from __future__ import annotations

import mimetypes
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..auth import is_demo_mode_enabled, is_evaluation_mode_enabled

router = APIRouter()

_PKG_DIR = Path(__file__).resolve().parents[1]
_TEMPLATES = Jinja2Templates(directory=str(_PKG_DIR / "templates"))


def _pkg_dir():
    return _PKG_DIR


@router.get("/")
def index():
    return RedirectResponse("/studio", status_code=307)


@router.get("/login")
def login_page(request: Request):
    if is_demo_mode_enabled():
        return RedirectResponse("/studio", status_code=307)
    return _TEMPLATES.TemplateResponse(request, "login.html", {"active_nav": "", "demo_mode": False, "evaluation_mode": is_evaluation_mode_enabled()})


@router.get("/admin/users")
def admin_users_page(request: Request):
    if is_demo_mode_enabled():
        return RedirectResponse("/studio", status_code=307)
    return _TEMPLATES.TemplateResponse(request, "admin_users.html", {"active_nav": "admin", "demo_mode": False})


@router.get("/admin/storage")
def admin_storage_page(request: Request):
    if is_demo_mode_enabled():
        return RedirectResponse("/studio", status_code=307)
    return _TEMPLATES.TemplateResponse(request, "admin_storage.html", {"active_nav": "storage", "demo_mode": False})


@router.get("/studio")
@router.get("/studio/upload")
@router.get("/studio/live-feed")
def studio_page(request: Request):
    return _TEMPLATES.TemplateResponse(request, "studio.html", {"active_nav": "studio", "demo_mode": is_demo_mode_enabled()})


@router.get("/studio/webcam")
def studio_webcam_redirect():
    return RedirectResponse("/studio/upload", status_code=307)


@router.get("/classrooms")
@router.get("/classrooms/{item_id}")
def classrooms_page(request: Request, item_id: str | None = None):
    return _TEMPLATES.TemplateResponse(request, "classrooms.html", {"active_nav": "classrooms", "item_id": item_id, "demo_mode": is_demo_mode_enabled()})


@router.get("/timetable")
@router.get("/timetable/{item_id}")
def timetable_page(request: Request, item_id: str | None = None):
    return _TEMPLATES.TemplateResponse(request, "timetable.html", {"active_nav": "timetable", "item_id": item_id, "demo_mode": is_demo_mode_enabled()})


@router.get("/reports")
@router.get("/reports/history")
@router.get("/reports/{item_id}")
@router.get("/lectures/{item_id}")
def reports_page(request: Request, item_id: str | None = None):
    return _TEMPLATES.TemplateResponse(request, "reports.html", {"active_nav": "reports", "item_id": item_id, "demo_mode": is_demo_mode_enabled()})


@router.get("/static/{asset_path:path}")
def static_asset(asset_path: str):
    static_root = (_PKG_DIR / "static").resolve()
    target = (static_root / asset_path).resolve()
    if not str(target).startswith(str(static_root)) or not target.is_file():
        raise HTTPException(404, "Static asset not found")
    media_type, _ = mimetypes.guess_type(str(target))
    if target.suffix == ".js":
        media_type = "application/javascript"
    elif target.suffix == ".css":
        media_type = "text/css"
    return FileResponse(target, media_type=media_type or "application/octet-stream")

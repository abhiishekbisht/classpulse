"""SPA page routes and compiled React frontend asset serving."""
from __future__ import annotations

import mimetypes
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

router = APIRouter()


def _root():
    from .. import server
    return server.ROOT


def _dist_dir():
    return _root() / "frontend" / "dist"


@router.get("/")
def index():
    return RedirectResponse("/studio", status_code=307)


@router.get("/login")
@router.get("/admin/users")
@router.get("/studio")
@router.get("/studio/upload")
@router.get("/studio/live-feed")
@router.get("/studio/webcam")
@router.get("/classrooms")
@router.get("/classrooms/{item_id}")
@router.get("/timetable")
@router.get("/timetable/{item_id}")
@router.get("/reports")
@router.get("/reports/history")
@router.get("/reports/{item_id}")
@router.get("/lectures/{item_id}")
def studio_spa(item_id: str | None = None):
    dist_index = _dist_dir() / "index.html"
    if dist_index.is_file():
        return FileResponse(dist_index)
    raise HTTPException(503, "Compiled frontend bundle not found. Run `npm run build` in frontend/.")


@router.get("/assets/{asset_path:path}")
def dist_asset(asset_path: str):
    assets_root = (_dist_dir() / "assets").resolve()
    target = (assets_root / asset_path).resolve()
    if not str(target).startswith(str(assets_root)) or not target.is_file():
        raise HTTPException(404, "Asset not found")
    media_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(target, media_type=media_type or "application/octet-stream")

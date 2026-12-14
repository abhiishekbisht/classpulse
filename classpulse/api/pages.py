"""SPA page routes and static frontend assets."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

router = APIRouter()


def _root():
    from .. import server
    return server.ROOT


@router.get("/")
def index():
    return RedirectResponse("/studio", status_code=307)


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
    return FileResponse(_root() / "web/studio.html")


@router.get("/static/{asset_name}")
def web_asset(asset_name: str):
    assets = {"tokens.css", "studio.css", "studio.js", "api.js", "management.js"}
    if asset_name not in assets:
        raise HTTPException(404, "Asset not found")
    media_type = "text/css" if asset_name.endswith(".css") else "application/javascript"
    return FileResponse(_root() / "web" / asset_name, media_type=media_type, headers={"Cache-Control": "no-store"})

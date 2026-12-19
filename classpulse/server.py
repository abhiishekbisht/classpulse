"""Local-only ClassPulse Studio API."""
from contextlib import asynccontextmanager
import fcntl
import hashlib
import json
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api.auth import router as auth_router
from .api.classrooms import router as classrooms_router
from .api.data_management import router as data_management_router
from .api.pages import router as pages_router
from .api.reports import router as reports_router
from .api.timetable import router as timetable_router
from .auth import AuthContext, is_demo_mode_enabled, require_admin, resolve_auth_context
from .capacity import CapacityUnavailable, admission_status, require_capacity
from .core.config import (
    ALLOWED_HOSTS,
    APP_NAME,
    APP_VERSION,
    DEFAULT_IMAGE_SIZE,
    DEFAULT_PROFILE,
    DEFAULT_RECORDED_PROFILE,
    DEFAULT_SAMPLING_FPS,
    MAX_CONCURRENT_UPLOADS,
    MAX_RECORDING_BYTES,
    MIN_FREE_BYTES,
    PRODUCTION_MODE,
    PUBLIC_ORIGIN,
    ROOT,
    SESSION_COOKIE_NAME,
)
from .classroom_timetable import ClassroomRepository, TimetableRepository
from .database import db_error, get_engine
from .detection_store import DetectionStore
from .frame_folder import import_frame_folder
from .live_feed import LiveFeedManager
from .monitor import Monitor
from .pipeline_errors import log_failure
from .punctuality import LecturePunctualityEngine, ScheduledLectureMonitor
from .recording_video import fingerprint
from .recordings import EXTENSIONS, RecordingCatalog, RecordingError, UploadCoordinator
from .registry import selected_teacher
from .repositories import StudioRepository
from .webcam import WebcamInferenceManager

UPLOAD_COORDINATOR = UploadCoordinator()
monitor = Monitor(ROOT)
webcam = WebcamInferenceManager(ROOT)
webcam_manager = webcam
live_feed = LiveFeedManager(ROOT, webcam)
punctuality_engine = LecturePunctualityEngine()
webcam_session_id: str | None = None
webcam_snapshot: dict | None = None
webcam_lock = threading.Lock()
scheduled_monitor = ScheduledLectureMonitor(live_feed=live_feed, webcam=webcam, monitor=monitor, transition_lock=webcam_lock)


def recording_catalog():
    return RecordingCatalog(ROOT)


def _model_health():
    try:
        spec = selected_teacher(ROOT)
        from .inference_config import load_profiles
        profile_path = ROOT / "configs/inference_profiles.json"
        data = json.loads(profile_path.read_text())
        load_profiles(profile_path)
        profile, _, tracking, role_id, role, preferred_device = Monitor.recorded_baseline(ROOT, profile_id="hybrid_g3")
        return {"status": "ready", "issues": [], "selected_model": spec.version,
                "checkpoint_sha256": spec.sha256,
                "requested_device": preferred_device,
                "profile": profile.identifier,
                "role_mode": role.mode,
                "imgsz": profile.image_size,
                "sampling_fps": profile.sampling_fps,
                "allow_track_recovery": tracking.allow_track_recovery}
    except Exception as exc:
        log_failure("health", "model_configuration", exc)
        return {"status": "degraded", "issues": ["Model configuration is unavailable."], "profile": "hybrid_g3"}


def _verify_demo_loopback_bind() -> None:
    import os, sys
    from .auth import is_evaluation_mode_enabled
    eval_raw = os.environ.get("CLASSPULSE_EVALUATION_MODE", "0").strip() == "1"
    if eval_raw and os.environ.get("CLASSPULSE_ENV", "development").lower() == "production":
        raise RuntimeError("CLASSPULSE_EVALUATION_MODE cannot be enabled in production.")
    if not is_demo_mode_enabled() and not is_evaluation_mode_enabled():
        return
    for i, arg in enumerate(sys.argv):
        host = None
        if arg == "--host" and i + 1 < len(sys.argv):
            host = sys.argv[i + 1]
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]
        if host and host.strip().lower() not in {"127.0.0.1", "localhost", "::1", "[::1]"}:
            mode_name = "CLASSPULSE_EVALUATION_MODE" if is_evaluation_mode_enabled() else "CLASSPULSE_DEMO_MODE"
            raise RuntimeError(f"{mode_name} refuses non-loopback host binding: {host}")


@asynccontextmanager
async def lifespan(app):
    _verify_demo_loopback_bind()
    runtime = ROOT / "private-data/runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    with (runtime / "studio.lock").open("a") as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another ClassPulse Studio server owns this project. Use one worker.") from exc
        try:
            try:
                with get_engine().connect() as conn:
                    conn.exec_driver_sql("SELECT 1")
            except Exception as exc:
                raise RuntimeError(db_error(exc)) from exc
            from .auth import seed_evaluation_accounts
            seed_evaluation_accounts()
            scheduled_monitor.start()
            yield
        finally:
            scheduled_monitor.stop()
            if scheduled_monitor.active_session_id and live_feed.active:
                live_feed.stop(scheduled_monitor.active_session_id, suspend=True)
            if live_feed.active or live_feed.connected:
                live_feed.disconnect()
            if webcam.active:
                webcam.stop()
            with monitor.lock:
                active = monitor.active
                if active and monitor.worker and monitor.worker.is_alive():
                    active.cancel.set()
                    monitor.worker.join()


app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url=None if PRODUCTION_MODE else "/docs",
    redoc_url=None if PRODUCTION_MODE else "/redoc",
    openapi_url=None if PRODUCTION_MODE else "/openapi.json",
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
app.include_router(pages_router)
app.include_router(auth_router)
app.include_router(classrooms_router)
app.include_router(timetable_router)
app.include_router(reports_router)
app.include_router(data_management_router)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' ws: wss:; "
        "frame-ancestors 'none'; base-uri 'self'",
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _allowed_browser_origin(origin: str | None, host: str | None) -> bool:
    if not origin:
        return True
    if PUBLIC_ORIGIN and origin == PUBLIC_ORIGIN:
        return urlparse(PUBLIC_ORIGIN).netloc == host
    if PRODUCTION_MODE or not host:
        return False
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    return (parsed.hostname in {"127.0.0.1", "localhost", "::1"}
            and origin == f"http://{host}" and not parsed.username and not parsed.password)


@app.middleware("http")
async def upload_content_length_limit(request: Request, call_next):
    if request.url.path == "/api/recordings/upload" and request.method == "POST":
        if not _allowed_browser_origin(request.headers.get("origin"), request.headers.get("host")):
            return JSONResponse({"detail": "Upload origin is not permitted"}, status_code=403)
        try:
            length = int(request.headers.get("content-length", ""))
        except ValueError:
            return JSONResponse({"detail": "Content-Length required for upload"}, status_code=411)
        if length < 0 or length > MAX_RECORDING_BYTES + 65536:
            return JSONResponse({"detail": "Upload exceeds configured size limit"}, status_code=413)
    return await call_next(request)


@app.get("/api/health")
def health():
    try:
        with get_engine().connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except Exception as exc:
        raise HTTPException(503, db_error(exc)) from exc
    result = _model_health()
    result.update(version=APP_VERSION, database="PostgreSQL", database_status="connected")
    return result


@app.exception_handler(RecordingError)
async def recording_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status,
                        headers={"Cache-Control": "no-store"})


@app.exception_handler(Exception)
async def application_error(request, exc):
    from sqlalchemy.exc import SQLAlchemyError
    if isinstance(exc, SQLAlchemyError):
        return JSONResponse({"detail": db_error(exc)}, status_code=503)
    return JSONResponse({"detail": "ClassPulse could not complete the request. See the local server log."}, status_code=500)


@app.get("/api/studio/workspace")
def get_studio_workspace(auth: AuthContext = Depends(require_admin)):
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", auth.user.admin_id)
    ws_path = ROOT / "private-data/runtime" / f"studio_workspace_{safe_id}.json"
    data = {}
    if ws_path.is_file():
        try:
            data = json.loads(ws_path.read_text())
        except Exception:
            data = {}
    rec_id = data.get("recording_id")
    sess_id = data.get("session_id")
    recording_missing = False
    if rec_id and not recording_catalog().get(rec_id):
        recording_missing = True
        data["recording_id"] = None
    active_sess = monitor.active.snapshot if (monitor.active and monitor.active.id == sess_id) else None
    if sess_id and active_sess is None:
        try:
            if StudioRepository().analysis_snapshot(sess_id) is None:
                data["session_id"] = None
        except ValueError:
            data["session_id"] = None
    return {**data, "recording_missing": recording_missing}


@app.put("/api/studio/workspace")
def save_studio_workspace(payload: dict, auth: AuthContext = Depends(require_admin)):
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", auth.user.admin_id)
    ws_path = ROOT / "private-data/runtime" / f"studio_workspace_{safe_id}.json"
    ws_path.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "recording_id": payload.get("recording_id") or None,
        "session_id": payload.get("session_id") or None,
        "source_mode": payload.get("source_mode") or "upload",
        "lecture_occurrence_id": payload.get("lecture_occurrence_id") or None,
        "playback_time": float(payload.get("playback_time") or 0.0),
        "playback_rate": float(payload.get("playback_rate") or 1.0),
    }
    tmp = ws_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean))
    os.replace(tmp, ws_path)
    return clean


@app.get("/api/recordings")
def list_recordings(_auth: AuthContext = Depends(require_admin)):
    return {"recordings": recording_catalog().list()}


@app.get("/api/recordings/{recording_id}")
def recording_details(recording_id: str, _auth: AuthContext = Depends(require_admin)):
    item = recording_catalog().get(recording_id)
    if not item:
        raise HTTPException(404, "Recording not found")
    return item


@app.post("/api/recordings/upload")
async def upload_recording(request: Request, file: UploadFile = File(...), _auth: AuthContext = Depends(require_admin)):
    if not _allowed_browser_origin(request.headers.get("origin"), request.headers.get("host")):
        raise HTTPException(403, "Upload origin is not permitted")
    name = file.filename or ""
    if not name or name != Path(name).name or "\\" in name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, "Provide a filename without directory components")
    suffix = Path(name).suffix.lower()
    if suffix not in EXTENSIONS:
        raise HTTPException(422, "Supported extensions: MP4, MOV, AVI and MKV")
    catalog = recording_catalog()
    catalog.uploads.mkdir(parents=True, exist_ok=True)
    if catalog.uploads.is_symlink() or not catalog.uploads.resolve().is_relative_to(ROOT.resolve()):
        raise HTTPException(400, "Upload storage path is unsafe")
    try:
        expected = max(0, int(request.headers.get("content-length", "0")))
    except ValueError:
        expected = 0
    first_chunk = await file.read(1024 * 1024)
    if not first_chunk:
        raise HTTPException(422, "The selected file is empty")
    if len(first_chunk) > MAX_RECORDING_BYTES:
        raise HTTPException(413, "Upload exceeds configured size limit")
    if expected > MAX_RECORDING_BYTES:
        raise HTTPException(413, "Upload exceeds configured size limit")
    token = UPLOAD_COORDINATOR.begin(catalog.uploads, min(expected, MAX_RECORDING_BYTES),
                                    MIN_FREE_BYTES, max_concurrent=MAX_CONCURRENT_UPLOADS)
    partial = None
    try:
        digest = hashlib.sha256()
        size = len(first_chunk)
        digest.update(first_chunk)
        with tempfile.NamedTemporaryFile(dir=catalog.uploads, prefix=".partial-", delete=False) as out:
            partial = Path(out.name)
            out.write(first_chunk)
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_RECORDING_BYTES:
                    raise HTTPException(413, "Upload exceeds configured size limit")
                UPLOAD_COORDINATOR.ensure_additional(token, catalog.uploads, size, MIN_FREE_BYTES)
                digest.update(chunk)
                out.write(chunk)
        if not size:
            raise HTTPException(422, "The selected file is empty")
        checksum = digest.hexdigest()
        if PRODUCTION_MODE and os.environ.get("CLASSPULSE_PUBLIC_DEMO") == "1":
            allowed = {item.strip().lower() for item in
                       os.environ.get("CLASSPULSE_DEMO_UPLOAD_SHA256", "").split(",")}
            if checksum not in allowed:
                raise HTTPException(403, "Only approved demonstration recordings can be uploaded.")
        target = catalog.uploads / (uuid.uuid4().hex + suffix)
        partial.replace(target)
        partial = target
        item, duplicate = catalog.add(target, "uploaded", checksum,
                                      local_test_permitted=True, original_filename=name)
        if duplicate:
            target.unlink(missing_ok=True)
            partial = None
        else:
            # The catalog now owns the completed file. The finally block only
            # removes unfinished uploads and must not delete this target.
            partial = None
        return {"recording": item, "duplicate": duplicate}
    finally:
        UPLOAD_COORDINATOR.release(token)
        await file.close()
        if partial is not None:
            partial.unlink(missing_ok=True)


@app.post("/api/recordings/{recording_id}/validate")
def validate_recording(recording_id: str, request: Request, _auth: AuthContext = Depends(require_admin)):
    origin = request.headers.get("origin")
    allowed_origin = (_allowed_browser_origin(origin, request.headers.get("host")) if PRODUCTION_MODE
                      else not origin or origin == str(request.base_url).rstrip("/"))
    if request.headers.get("sec-fetch-site") == "cross-site" or not allowed_origin:
        raise HTTPException(403, "Validate recordings from the same Studio origin.")
    item = recording_catalog().validate(recording_id)
    if item is None:
        raise HTTPException(404, "Recording not found")
    if item["processing_status"] != "validated":
        raise HTTPException(422, item["validation"])
    return item


def open_recording_media(recording_id: str):
    with recording_catalog().media(recording_id) as media:
        yield media


def recording_range(value: str, size: int):
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", value, re.IGNORECASE)
    if match and any(match.groups()):
        first, last = match.groups()
        try:
            start = int(first) if first else max(0, size - int(last))
            end = min(int(last), size - 1) if first and last else size - 1
            if 0 <= start <= end < size:
                return start, end
        except ValueError:
            pass
    raise HTTPException(416, "Request one satisfiable byte range.",
                        headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes", "Cache-Control": "no-store"})


@app.api_route("/api/recordings/{recording_id}/media", methods=["GET", "HEAD"])
def recording_media(request: Request, media=Depends(open_recording_media), _auth: AuthContext = Depends(require_admin)):
    stream, result = media
    size = result["fingerprint"][2]
    etag = '"' + result["checksum"] + '"'
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store", "ETag": etag,
               "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff"}
    start, end, status = 0, size - 1, 200
    if "range" in request.headers and request.headers.get("if-range", etag) == etag:
        start, end = recording_range(",".join(request.headers.getlist("range")), size)
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        status = 206
    headers["Content-Length"] = str(end - start + 1)
    if request.method == "HEAD":
        return Response(status_code=status, headers=headers, media_type=result["media_type"])

    def chunks():
        offset = start
        while offset <= end:
            chunk = os.pread(stream.fileno(), min(64 * 1024, end - offset + 1), offset)
            if not chunk or fingerprint(stream) != result["fingerprint"]:
                raise OSError("Recording changed during playback.")
            yield chunk
            offset += len(chunk)
    return StreamingResponse(chunks(), status_code=status, headers=headers, media_type=result["media_type"])


class FrameFolderImportRequest(BaseModel):
    folder_path: str
    fps: float = Field(default=5.0, ge=0.1, le=60.0)
    local_test_permitted: bool = False


@app.post("/api/recordings/import-folder", status_code=201)
def import_recording_folder(request: FrameFolderImportRequest, _auth: AuthContext = Depends(require_admin)):
    if PRODUCTION_MODE and os.environ.get("CLASSPULSE_PUBLIC_DEMO") == "1":
        raise HTTPException(403, "Use the upload form for this deployment.")
    try:
        return import_frame_folder(
            ROOT,
            request.folder_path,
            fps=request.fps,
            local_test_permitted=request.local_test_permitted,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Frame folder import failed: {exc}") from exc


class StartRequest(BaseModel):
    recording_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    device: str | None = Field(default=None, pattern=r"^(mps|cpu|cuda)$")
    mode: str = Field(default="live", pattern=r"^(live|fast)$")
    fps_preset: str = Field(default="adaptive", pattern=r"^(adaptive|5|10|15|30)$")
    lecture_occurrence_id: str | None = None
    recording_offset_seconds: float | None = Field(default=None, ge=-86400, le=86400)


@app.post("/api/monitor", status_code=202)
def start_monitor(request: StartRequest, _auth: AuthContext = Depends(require_admin)):
    try:
        with webcam_lock:
            if webcam.active or live_feed.active:
                raise RuntimeError("Stop webcam or live feed detection before analyzing an uploaded video.")
            require_capacity()
            session_id = monitor.start(
                source=request.recording_id,
                device=request.device,
                profile_id=DEFAULT_RECORDED_PROFILE,
                room="Standalone video",
                mode=request.mode,
                fps_preset=request.fps_preset,
                lecture_occurrence_id=request.lecture_occurrence_id,
                recording_offset_seconds=request.recording_offset_seconds,
            )
        return {"session_id": session_id, "model_profile": DEFAULT_RECORDED_PROFILE}
    except CapacityUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


class WebcamStartRequest(BaseModel):
    camera_label: str | None = None
    lecture_occurrence_id: str | None = None


@app.post("/api/webcam/start", status_code=202)
def start_webcam(request: WebcamStartRequest, _auth: AuthContext = Depends(require_admin)):
    from .pipeline_errors import PipelineFailure, failure_stage, log_failure, persist, public_error

    global webcam_session_id, webcam_snapshot
    with webcam_lock:
        if webcam.active or live_feed.active or (monitor.worker and monitor.worker.is_alive()):
            raise HTTPException(409, "Another inference session is running.")
        try:
            require_capacity()
        except CapacityUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        identifier = uuid.uuid4().hex
        lecture_context = None
        classroom_id = None
        geometry = None
        if request.lecture_occurrence_id:
            found = TimetableRepository().get_occurrence_with_classroom(request.lecture_occurrence_id)
            if not found:
                raise HTTPException(422, "Selected lecture occurrence was not found.")
            occ, cls_row = found
            classroom_id = occ["classroom_id"]
            if cls_row.get("calibration"):
                from .calibration import CameraCalibration
                geometry = CameraCalibration.from_dict(cls_row["calibration"])
            lecture_context = {
                "occurrence_id": occ["id"],
                "classroom_id": classroom_id,
                "room_code": cls_row.get("room_code"),
                "department": cls_row.get("department"),
                "subject": occ["subject"],
                "assigned_faculty": occ["assigned_faculty"],
                "faculty_role_note": "Timetable metadata only; not a model-verified identity.",
                "occurrence_date": occ["occurrence_date"],
                "timezone": occ["timezone"],
                "scheduled_start_at": occ["scheduled_start_at"],
                "scheduled_end_at": occ["scheduled_end_at"],
            }
        role_profile = DEFAULT_RECORDED_PROFILE if lecture_context else DEFAULT_PROFILE
        snapshot = dict(session_id=identifier, source_id=None, source_mode="webcam_neural",
            lecture_context=lecture_context,
            lifecycle="RUNNING", duration=0.0, elapsed=0.0, frame_width=None, frame_height=None,
            model_version="E02 + YOLO11n", tracker="ByteTrack + anonymous temporal tracker",
            performance=dict(configuration=dict(profile=role_profile, image_size=640, sampling_fps=5),
                             requested_device="mps", actual_device=None, frames_processed=0, dropped_preview_frames=0))
        repo = StudioRepository()
        try:
            persist(lambda: repo.create_analysis(
                identifier, None, source_type="webcam", model_profile=role_profile, classroom_id=classroom_id,
                lecture_occurrence_id=request.lecture_occurrence_id,
            ), session_id=identifier, stage="session_registration")
            webcam.start(device="mps", camera_label=request.camera_label,
                         classroom_context=bool(lecture_context), geometry=geometry, role_profile=role_profile)
            persist(lambda: repo.save_snapshot(snapshot), session_id=identifier, stage="session_persistence")
        except Exception as exc:
            if webcam.active:
                webcam.stop()
            stage = failure_stage(exc, "webcam_start")
            log_failure(identifier, stage, exc)
            if stage != "session_registration":
                snapshot.update(lifecycle="FAILED", report_ready=False, report_status="failed",
                                report_error=public_error(exc), failure_stage=stage)
                try:
                    persist(lambda: repo.save_snapshot(snapshot), session_id=identifier, stage="failed_status_persistence")
                except PipelineFailure as persist_error:
                    log_failure(identifier, "failed_status_persistence", persist_error)
            raise HTTPException(503, public_error(exc)) from exc
        webcam_session_id = identifier
        webcam_snapshot = snapshot
        return {"session_id": identifier}


@app.post("/api/webcam/{identifier}/frame")
async def webcam_frame(identifier: str, request: Request, seq: int, client_ts: float, _auth: AuthContext = Depends(require_admin)):
    from starlette.concurrency import run_in_threadpool
    if identifier != webcam_session_id or not webcam.active:
        raise HTTPException(404, "Webcam session is not active")
    if seq < 0 or client_ts < 0 or client_ts > 86400:
        raise HTTPException(422, "Invalid webcam frame timestamp")
    payload = await request.body()
    if not payload or len(payload) > 4 * 1024 * 1024:
        raise HTTPException(413, "Webcam frame must be a JPEG under 4 MiB")
    try:
        result = await run_in_threadpool(webcam.process_jpeg_bytes, payload, client_ts=client_ts, seq=seq)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if result.get("dropped"):
        return result
    with webcam_lock:
        if identifier != webcam_session_id or not webcam.active or webcam_snapshot is None:
            return {"dropped": True, "seq": seq}
        row = result["observation_row"]
        repo = StudioRepository()
        from .pipeline_errors import PipelineFailure, log_failure, persist
        try:
            persist(lambda: repo.append_observations(identifier, [row]),
                    session_id=identifier, stage="observation_persistence")
            webcam_snapshot.update(duration=client_ts, elapsed=client_ts,
                frame_width=result["frame_width"], frame_height=result["frame_height"], frame=row,
                processed_observations=int(webcam_snapshot.get("processed_observations") or 0) + 1,
                role_decision=dict(status=result["role_state"]))
            webcam_snapshot["performance"].update(frames_processed=result["status"]["frames_analyzed"],
                dropped_preview_frames=result["status"]["dropped_frames"],
                actual_device=dict(teacher=result["status"].get("actual_device_teacher"),
                                   person=result["status"].get("actual_device_person")),
                inference_fps=result["status"]["effective_fps"], peak_rss_mb=result["status"]["peak_rss_mb"])
            persist(lambda: repo.save_snapshot(webcam_snapshot or {}),
                    session_id=identifier, stage="session_persistence")
        except PipelineFailure as exc:
            webcam.stop()
            webcam_snapshot.update(lifecycle="FAILED", report_ready=False, report_status="failed",
                                   report_error=str(exc), failure_stage=exc.stage)
            try:
                persist(lambda: repo.save_snapshot(webcam_snapshot or {}),
                        session_id=identifier, stage="failed_status_persistence")
            except PipelineFailure as persist_error:
                log_failure(identifier, "failed_status_persistence", persist_error)
            raise HTTPException(503, str(exc)) from exc
    result["session_id"] = identifier
    return result


@app.post("/api/webcam/{identifier}/stop")
def stop_webcam(identifier: str, _auth: AuthContext = Depends(require_admin)):
    global webcam_session_id, webcam_snapshot
    with webcam_lock:
        if identifier != webcam_session_id or not webcam.active or webcam_snapshot is None:
            raise HTTPException(404, "Webcam session is not active")
        webcam.stop()
        webcam_snapshot.update(lifecycle="FINALIZING", report_ready=False, report_status="generating",
                               analysis_complete=True,
                               expected_observation_count=int(webcam_snapshot.get("processed_observations") or 0))
        from .pipeline_errors import PipelineFailure, persist
        from .report_completion import complete_analysis_report
        try:
            persist(lambda: StudioRepository().save_snapshot(webcam_snapshot or {}),
                    session_id=identifier, stage="session_persistence")
            return complete_analysis_report(ROOT, identifier)
        except PipelineFailure as exc:
            raise HTTPException(503, str(exc)) from exc
        finally:
            webcam_session_id = None
            webcam_snapshot = None


class LiveFeedConnectRequest(BaseModel):
    stream_url: str


class LiveFeedStartRequest(BaseModel):
    stream_url: str | None = None
    mode: str = Field(default="live", pattern="^(live|fast)$")
    lecture_occurrence_id: str | None = None


@app.post("/api/live-feed/connect")
def connect_live_feed(request: LiveFeedConnectRequest, _auth: AuthContext = Depends(require_admin)):
    if live_feed.active or webcam.active or (monitor.worker and monitor.worker.is_alive()):
        raise HTTPException(409, "Stop active inference before connecting a live stream.")
    try:
        return live_feed.connect(request.stream_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/live-feed/start", status_code=202)
def start_live_feed(request: LiveFeedStartRequest, _auth: AuthContext = Depends(require_admin)):
    from .pipeline_errors import PipelineFailure, log_failure, public_error
    with webcam_lock:
        if live_feed.active or webcam.active or (monitor.worker and monitor.worker.is_alive()):
            raise HTTPException(409, "Another inference session is running.")
        identifier = uuid.uuid4().hex
        try:
            st = live_feed.start(identifier, stream_url=request.stream_url, mode=request.mode, lecture_occurrence_id=request.lecture_occurrence_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(502, public_error(exc)) from exc
        except (PipelineFailure, CapacityUnavailable) as exc:
            raise HTTPException(503, public_error(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            log_failure(identifier, "camera_start", exc)
            raise HTTPException(503, f"Live feed model could not start: {public_error(exc)}") from exc
        return {"session_id": identifier, **st}


@app.post("/api/live-feed/{identifier}/stop")
def stop_live_feed(identifier: str, _auth: AuthContext = Depends(require_admin)):
    try:
        snapshot = live_feed.stop(identifier)
    except KeyError as exc:
        raise HTTPException(404, "Live feed session is not active") from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    if not snapshot:
        raise HTTPException(404, "Live feed session is not active")
    return snapshot


@app.post("/api/live-feed/disconnect")
def disconnect_live_feed(_auth: AuthContext = Depends(require_admin)):
    try:
        return live_feed.disconnect()
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/live-feed/status")
def live_feed_status(_auth: AuthContext = Depends(require_admin)):
    return live_feed.status()


@app.post("/api/monitor/stop")
def stop_active_monitor(_auth: AuthContext = Depends(require_admin)):
    if not monitor.active:
        raise HTTPException(404, "No active analysis session")
    return stop_monitor(monitor.active.id)


@app.get("/api/monitor")
def monitor_status(_auth: AuthContext = Depends(require_admin)):
    return monitor.status()


@app.post("/api/monitor/{identifier}/stop")
def stop_monitor(identifier: str, _auth: AuthContext = Depends(require_admin)):
    try:
        return monitor.stop(identifier)
    except KeyError as exc:
        raise HTTPException(404, "Unknown analysis session") from exc


@app.get("/api/sessions")
def list_sessions(
    limit: int = 200,
    offset: int = 0,
    search: str | None = None,
    _auth: AuthContext = Depends(require_admin),
):
    sessions, total = StudioRepository().list_analyses_paged(limit=limit, offset=offset, search=search, root=ROOT)
    return {"sessions": sessions, "total": total, "limit": limit, "offset": offset}


@app.post("/api/reports/recover")
def recover_reports(_auth: AuthContext = Depends(require_admin)):
    return StudioRepository().recover_historical_reports(ROOT / "private-data/outputs")


@app.get("/api/system-info")
def system_info(_auth: AuthContext = Depends(require_admin)):
    from datetime import datetime, timedelta, timezone
    import shutil
    import subprocess
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from .models import Classroom, LectureOccurrence

    git_commit = "unknown"
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        git_commit = "unknown"
    spec = selected_teacher(ROOT)
    profile, _, tracking, role_id, role, preferred_device = Monitor.recorded_baseline(ROOT, profile_id=DEFAULT_RECORDED_PROFILE)
    now = datetime.now(timezone.utc)
    with Session(get_engine()) as db:
        configured = db.scalar(select(func.count()).select_from(Classroom).where(Classroom.camera_stream_url.is_not(None)))
        upcoming = db.scalar(select(func.count()).select_from(LectureOccurrence).where(
            LectureOccurrence.scheduled_start_at > now, LectureOccurrence.scheduled_start_at <= now + timedelta(hours=24),
            LectureOccurrence.lecture_status != "cancelled",
        ))
    camera = live_feed.status()
    disk = shutil.disk_usage(ROOT)
    return {
        "git_commit": git_commit,
        "env": os.getenv("CLASSPULSE_ENV", "development"),
        "database": "PostgreSQL",
        "model_profile": profile.identifier,
        "role_mode": role.mode,
        "operations": {
            "configured_cameras": configured or 0, "camera_connection_state": camera["connection_state"],
            "monitoring_session_id": camera["session_id"], "scheduled_occurrence_id": scheduled_monitor.active_occurrence_id,
            "upcoming_24h": upcoming or 0, "free_bytes": disk.free, "upload_min_free_bytes": MIN_FREE_BYTES,
            "monitoring_capacity": admission_status(),
        },
        "e02_model": {"version": spec.version, "sha256": spec.sha256},
        "inference": {
            "imgsz": profile.image_size,
            "sampling_fps": profile.sampling_fps,
            "nms_iou": profile.nms_iou,
            "role_confirmation_confidence": profile.role_confirmation_confidence,
            "device": preferred_device,
            "allow_track_recovery": tracking.allow_track_recovery,
        },
    }


@app.get("/api/monitor/{identifier}/detections")
def monitor_detections(identifier: str, t: float | None = None, tolerance: float = .75,
                       start: float = 0.0, end: float | None = None, limit: int = 200,
                       _auth: AuthContext = Depends(require_admin)):
    from .presence import project_observation

    snapshot = StudioRepository().analysis_snapshot(identifier)
    if snapshot is None and not (monitor.active and monitor.active.id == identifier):
        raise HTTPException(404, "Unknown analysis session")
    ledger = ((snapshot or {}).get("presence_ledger") or {}).get("intervals")
    store = DetectionStore()
    if t is not None:
        frame = store.query_nearest(identifier, t, tolerance=tolerance)
        return {"session_id": identifier, "target_seconds": t, "tolerance": tolerance,
                "total_indexed": store.count(identifier),
                "frame": project_observation(frame, ledger) if frame and ledger else frame}
    rows = store.query_window(identifier, start=start, end=end, limit=limit)
    return {"session_id": identifier, "start": start, "end": end,
            "total_indexed": store.count(identifier),
            "frames": [project_observation(row, ledger) for row in rows] if ledger else rows}


def _render_annotated_mp4(root: Path, identifier: str, sess: dict):
    from .annotator import FrameAnnotationState, annotate_video_from_states
    from .report_completion import output_folder
    source_id = sess.get("source_id")
    if not source_id:
        raise HTTPException(409, "Analysis session has no recorded source")
    frames = [frame for batch in StudioRepository().iter_observations(identifier) for frame in batch]
    if not frames:
        raise HTTPException(409, "No indexed observations are available for this session")
    from .calibration import CameraCalibration
    from .presence import project_observation
    timeline = (sess.get("presence_ledger") or {}).get("intervals")
    if timeline:
        frames = [project_observation(frame, timeline) for frame in frames]
    cal_path = root / "configs/calibration.json"
    geometry = CameraCalibration.from_file(cal_path) if cal_path.exists() else None
    duration = float(sess.get("duration") or frames[-1].get("source_video_seconds") or 30.0)
    states = [FrameAnnotationState(
        timestamp=float(frame.get("source_video_seconds") or 0.0),
        raw_present=(frame.get("observation") or {}).get("display", {}).get("teacher_present", frame.get("teacher_present") or "N/A"),
        highest_confidence=(frame.get("observation") or {}).get("display", {}).get("teacher_confidence", frame.get("confidence")),
        confidence_color=str(frame.get("confidence_color") or "N/A"),
        camera_health=str(frame.get("camera_health") or "healthy"),
        role_confirmed=bool(frame.get("role_confirmed")),
        confirmed_track_id=None,
        start_status="Standalone video", presence_ratio=0.0, criterion="DETECTION",
        detections=list(frame.get("detections") or []), duration=duration, sampled=True,
        observation=frame.get("observation"))
        for frame in frames]
    out_path = output_folder(root, identifier) / "annotated.mp4"
    if out_path.is_symlink():
        raise ValueError("Unsafe annotated video path")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_path.parent / f".annotated.mp4.tmp-{os.getpid()}.mp4"
    catalog = RecordingCatalog(root)
    try:
        with catalog.analysis(source_id) as source:
            source.check_access()
            info = annotate_video_from_states(Path(source.decoder_path), tmp_mp4, states,
                                              geometry=geometry, title="ClassPulse Studio")
        os.replace(tmp_mp4, out_path)
    except RecordingError as exc:
        tmp_mp4.unlink(missing_ok=True)
        raise HTTPException(exc.status, str(exc)) from exc
    except Exception:
        tmp_mp4.unlink(missing_ok=True)
        raise
    return out_path, info


@app.post("/api/monitor/{identifier}/export-annotated-mp4")
def export_annotated_mp4(identifier: str, _auth: AuthContext = Depends(require_admin)):
    from .pipeline_errors import persist
    from .report_archive import archive_folder
    from .report_completion import report_lock, _file_output
    _report_id(identifier)
    with report_lock(ROOT, identifier) as folder:
        repo = StudioRepository()
        sess = repo.analysis_snapshot(identifier)
        if sess is None:
            raise HTTPException(404, "Analysis session not found")
        if sess.get("lifecycle") != "COMPLETED" and not sess.get("recovered_from_disk"):
            raise HTTPException(409, "Video export is available after analysis")
        identifier = sess.get("session_id") or identifier
        existing = archive_folder(folder.parent, identifier) / "annotated.mp4"
        info = {}
        if not existing.is_file() or existing.is_symlink():
            if not sess.get("report_validation"):
                raise HTTPException(409, "Start a new analysis to export a historical session")
            if "annotated.mp4" in sess["report_validation"]["artifacts"]:
                raise HTTPException(409, "The validated video is missing; retry the report to restore it")
            out_path, info = _render_annotated_mp4(ROOT, identifier, sess)
            sess.update(annotated_mp4_ready=True, annotated_mp4_status="ready")
            output = _file_output(out_path.parent, out_path.name, "annotated_mp4")
            persist(lambda: repo.complete_report(sess, [output]), session_id=identifier, stage="video_registry")
    info.pop("output_video", None)
    return {"session_id": identifier, "url": f"/api/monitor/{identifier}/annotated-mp4", **info}


@app.get("/api/monitor/{identifier}/annotated-mp4")
def get_annotated_mp4(identifier: str, _auth: AuthContext = Depends(require_admin)):
    from .report_archive import archive_folder
    from .report_completion import artifact_verified, output_folder
    _report_id(identifier)
    sess = StudioRepository().analysis_snapshot(identifier) or {}
    if sess and sess.get("lifecycle") != "COMPLETED" and not sess.get("recovered_from_disk"):
        raise HTTPException(409, "Video export is available after analysis")
    folder = output_folder(ROOT, sess.get("session_id") or identifier)
    path = archive_folder(folder.parent, folder.name) / "annotated.mp4"
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Annotated MP4 has not been exported")
    if ("annotated.mp4" in (sess.get("report_validation") or {}).get("artifacts", {})
            and not artifact_verified(path.parent, path.name, sess)):
        raise HTTPException(409, "The validated video has changed; retry the report to restore it")
    return FileResponse(path, media_type="video/mp4", filename="classpulse_annotated.mp4")


@app.get("/api/monitor/{identifier}")
def persisted_status(identifier: str, _auth: AuthContext = Depends(require_admin)):
    try:
        uuid.UUID(identifier)
    except ValueError:
        raise HTTPException(404, "Analysis session not found")
    current = monitor.status() if monitor.active and monitor.active.id == identifier else live_feed.snapshot_for(identifier)
    if current and current.get("lifecycle") not in {"COMPLETED", "FAILED"}:
        return current
    snapshot = StudioRepository().analysis_snapshot(identifier)
    if current and (not snapshot or (current.get("lifecycle") == "FAILED"
                                    and snapshot.get("lifecycle") not in {"COMPLETED", "FAILED"})):
        return current
    if not snapshot:
        raise HTTPException(404, "Analysis session not found")
    if snapshot.get("source_mode") == "recorded_neural" and not _report_worker_active(identifier):
        if snapshot.get("lifecycle") in {"RUNNING", "FINALIZING"}:
            return dict(snapshot, lifecycle="INTERRUPTED",
                        error="The analysis worker stopped. Start a new analysis to preserve tracking consistency.")
        from .presence import incomplete_recorded_tail
        tail = incomplete_recorded_tail(snapshot)
        if snapshot.get("lifecycle") == "COMPLETED" and tail is not None:
            return dict(snapshot, lifecycle="INCOMPLETE", progress=tail / snapshot["duration"],
                        error="The saved report contains an unprocessed source tail.")
    return snapshot


@app.get("/api/monitor/{identifier}/stream")
async def progressive_stream(identifier: str, request: Request, _auth: AuthContext = Depends(require_admin)):
    import asyncio
    import time
    channel = monitor.channels.get(identifier) or live_feed.channels.get(identifier)
    if channel is None:
        raise HTTPException(404, "No active preview for this session; use saved playback")
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    async def events():
        seq = 0
        last_recheck = time.monotonic()
        while not await request.is_disconnected():
            if time.monotonic() - last_recheck >= 2.0:
                last_recheck = time.monotonic()
                try:
                    ctx = resolve_auth_context(request, session_cookie)
                    if not ctx.fully_authenticated:
                        yield "event: unauthorized\ndata: {}\n\n"
                        break
                except HTTPException:
                    yield "event: unauthorized\ndata: {}\n\n"
                    break
            new_seq, frame, closed = await asyncio.to_thread(channel.next, seq)
            if new_seq > seq and frame:
                payload = dict(frame, dropped_preview_frames=max(0,new_seq-seq-1))
                yield "event: frame\ndata: " + json.dumps(payload) + "\n\n"
                seq = new_seq
            elif not closed:
                yield ": keepalive\n\n"
            if closed:
                yield "event: complete\ndata: " + json.dumps(dict(lifecycle=channel.lifecycle,session_id=identifier)) + "\n\n"
                break
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})


@app.websocket("/ws/monitor/{identifier}")
async def progressive_websocket(identifier: str, websocket: WebSocket):
    import asyncio
    import time
    if not _allowed_browser_origin(websocket.headers.get("origin"), websocket.headers.get("host")):
        await websocket.close(code=4403)
        return
    session_cookie = websocket.cookies.get(SESSION_COOKIE_NAME)
    try:
        ctx = resolve_auth_context(websocket, session_cookie)
        if not ctx.fully_authenticated:
            await websocket.close(code=4401)
            return
    except HTTPException:
        await websocket.close(code=4401)
        return
    channel = monitor.channels.get(identifier) or live_feed.channels.get(identifier)
    if channel is None:
        for _ in range(20):
            await asyncio.sleep(0.05)
            channel = monitor.channels.get(identifier) or live_feed.channels.get(identifier)
            if channel is not None:
                break
    if channel is None:
        await websocket.close(code=4404)
        return
    await websocket.accept()
    seq = 0
    last_recheck = time.monotonic()
    try:
        while True:
            if time.monotonic() - last_recheck >= 2.0:
                last_recheck = time.monotonic()
                try:
                    ctx = resolve_auth_context(websocket, session_cookie)
                    if not ctx.fully_authenticated:
                        await websocket.send_json({"event": "unauthorized"})
                        await websocket.close(code=4401)
                        return
                except HTTPException:
                    await websocket.send_json({"event": "unauthorized"})
                    await websocket.close(code=4401)
                    return
            new_seq, frame, closed = await asyncio.to_thread(channel.next, seq)
            if new_seq > seq and frame:
                payload = dict(frame, event="frame", dropped_preview_frames=max(0, new_seq - seq - 1))
                await websocket.send_json(payload)
                seq = new_seq
            if closed:
                await websocket.send_json({"event": "complete", "lifecycle": channel.lifecycle, "session_id": identifier})
                await websocket.close(code=1000)
                return
    except WebSocketDisconnect:
        return


def _report_worker_active(identifier: str) -> bool:
    return bool(
        (monitor.active and monitor.active.id == identifier and monitor.worker and monitor.worker.is_alive())
        or (live_feed.active and live_feed.snapshot_for(identifier))
        or (webcam.active and webcam_session_id == identifier)
    )


def _report_id(identifier: str) -> None:
    try:
        uuid.UUID(identifier)
    except ValueError as exc:
        raise HTTPException(404, "Analysis session not found") from exc


def report_path(identifier: str, extension: str) -> Path:
    from .pipeline_errors import PipelineFailure
    from .report_completion import artifact_verified, complete_analysis_report, output_folder
    from .report_archive import FORMATS, archive_folder

    _report_id(identifier)
    name = FORMATS.get(extension)
    if not name:
        raise HTTPException(404, "Unknown report format")
    snapshot = StudioRepository().analysis_snapshot(identifier)
    identifier = (snapshot or {}).get("session_id") or identifier
    try:
        folder = output_folder(ROOT, identifier)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    path = folder / name
    if snapshot and snapshot.get("report_ready") and snapshot.get("report_validation"):
        if artifact_verified(folder, name, snapshot):
            return path
        raise HTTPException(409, "The validated report artifact has changed; retry is required")
    # Previously published artifacts are still available as a read-only archive.
    if snapshot is None or ((snapshot.get("lifecycle") == "COMPLETED" or snapshot.get("recovered_from_disk"))
                            and not snapshot.get("analysis_complete") and snapshot.get("report_status") != "failed"):
        path = archive_folder(folder.parent, identifier) / name
        if path.is_file() and not path.is_symlink():
            return path
        raise HTTPException(404, "This report format is missing from the archive")
    if snapshot is None:
        raise HTTPException(404, "Analysis session not found")
    if snapshot.get("report_status") == "failed":
        raise HTTPException(409, snapshot.get("report_error") or "Report generation failed; retry required")
    if snapshot.get("lifecycle") == "FINALIZING" and not _report_worker_active(identifier):
        try:
            completed = complete_analysis_report(ROOT, identifier)
            if artifact_verified(folder, name, completed):
                return path
        except PipelineFailure as exc:
            raise HTTPException(409, str(exc)) from exc
    raise HTTPException(409, "Report is available after validated analysis")


@app.post("/api/monitor/{identifier}/report/retry")
def retry_analysis_report(identifier: str, _auth: AuthContext = Depends(require_admin)):
    from .pipeline_errors import PipelineFailure
    from .report_completion import complete_analysis_report, output_folder
    from .report_archive import archive_folder, archived_formats

    _report_id(identifier)
    snapshot = StudioRepository().analysis_snapshot(identifier)
    if snapshot is None:
        raise HTTPException(404, "Analysis session not found")
    identifier = snapshot.get("session_id") or identifier
    if _report_worker_active(identifier):
        raise HTTPException(409, "Analysis is still active")
    try:
        folder = output_folder(ROOT, identifier)
        if (not snapshot.get("analysis_complete") and not snapshot.get("report_validation")
                and archived_formats(archive_folder(folder.parent, identifier))):
            raise HTTPException(409, "Historical reports are preserved. Start a new analysis to generate a current report.")
        finished = complete_analysis_report(ROOT, identifier, explicit_retry=True)
    except (PipelineFailure, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"session_id": identifier, "report_ready": finished["report_ready"], "report_status": finished["report_status"]}


@app.get("/api/monitor/{identifier}/report")
def analysis_report(identifier: str, _auth: AuthContext = Depends(require_admin)):
    from .report_archive import FORMATS, archive_key, assess_archive, load_inventory
    from .report_completion import artifact_verified

    path = report_path(identifier, "json")
    try:
        report = json.loads(path.read_text())
        if not isinstance(report, dict):
            raise ValueError("Report JSON is not an object")
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "This report JSON is unreadable") from exc
    snapshot = StudioRepository().analysis_snapshot(identifier) or {}
    if snapshot.get("report_validation"):
        formats = [ext for ext, name in FORMATS.items()
                   if artifact_verified(path.parent, name, snapshot)]
        label = dict(status="valid" if len(formats) == len(FORMATS) else "incomplete", formats=formats,
                     monitoring_status=snapshot["report_validation"].get("monitoring_status"))
    else:
        inventory = load_inventory(ROOT).get(archive_key(identifier)) or {}
        benchmark = inventory.get("benchmark_result")
        label = assess_archive(path.parent, benchmark={
            "filename": inventory["recording_filename"], "manifest": benchmark,
        } if benchmark else None)
    return dict(report, artifact_integrity=label)


@app.get("/api/monitor/{identifier}/report.{extension}")
def download_analysis_report(identifier: str, extension: str, _auth: AuthContext = Depends(require_admin)):
    path = report_path(identifier,extension)
    return FileResponse(path,filename=path.name,media_type={"json":"application/json","csv":"text/csv","pdf":"application/pdf"}[extension])


@app.get("/api/monitor/{identifier}/evidence/{filename}")
def report_evidence(identifier: str, filename: str, _auth: AuthContext = Depends(require_admin)):
    from .report_completion import artifact_verified

    folder = report_path(identifier,"json").parent
    if not re.fullmatch(r"evidence-[0-9]{2}\.jpg",filename):
        raise HTTPException(404,"Evidence not found")
    path=folder/filename
    snapshot = StudioRepository().analysis_snapshot(identifier) or {}
    if (path.is_symlink() or not path.is_file()
            or (snapshot.get("report_validation") and not artifact_verified(folder, filename, snapshot))):
        raise HTTPException(404,"Evidence not found")
    return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"private, no-store"})


@app.get("/evidence/{session_id}/{filename}")
def evidence_frame_file(session_id: str, filename: str, _auth: AuthContext = Depends(require_admin)):
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.jpg", filename) or not re.fullmatch(r"[A-Za-z0-9_-]+", session_id):
        raise HTTPException(404, "Evidence not found")
    try:
        uuid.UUID(session_id)
    except ValueError:
        pass
    else:
        if StudioRepository().analysis_snapshot(session_id):
            return report_evidence(session_id, filename, _auth)
    ev_path = ROOT / "data" / "evidence" / session_id / filename
    if ev_path.resolve() != ev_path or not ev_path.is_file():
        return report_evidence(session_id, filename, _auth)
    return FileResponse(ev_path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})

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

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .database import db_error, get_engine
from .detection_store import DetectionStore
from .monitor import Monitor
from .recording_video import fingerprint
from .recordings import EXTENSIONS, RecordingCatalog, RecordingError, UploadCoordinator
from .frame_folder import import_frame_folder
from .registry import selected_teacher
from .repositories import StudioRepository
from .webcam import WebcamInferenceManager
from .live_feed import LiveFeedManager
from .classroom_timetable import ClassroomRepository, TimetableRepository
from .bulk_import import (
    CLASSROOM_TEMPLATE_HEADERS,
    CLASSROOM_TEMPLATE_SAMPLE,
    TIMETABLE_TEMPLATE_HEADERS,
    TIMETABLE_TEMPLATE_SAMPLE,
    build_csv_bytes,
    build_xlsx_bytes,
    commit_classroom_import,
    commit_timetable_import,
    preview_classroom_import,
    preview_timetable_import,
)
from .exception_reports import ExceptionReportRepository
from .lecture_history import LectureHistoryRepository
from .punctuality import LecturePunctualityEngine, ScheduledLectureMonitor

ROOT = Path(__file__).resolve().parents[1]
MAX_RECORDING_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MAX_BYTES", str(2 * 1024**3)))
MIN_FREE_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MIN_FREE_BYTES", str(10 * 1024**3)))
MAX_CONCURRENT_UPLOADS = int(os.environ.get("CLASSPULSE_MAX_CONCURRENT_UPLOADS", "2"))
UPLOAD_COORDINATOR = UploadCoordinator()
monitor = Monitor(ROOT)
webcam = WebcamInferenceManager(ROOT)
webcam_manager = webcam
live_feed = LiveFeedManager(ROOT, webcam)
punctuality_engine = LecturePunctualityEngine()
scheduled_monitor = ScheduledLectureMonitor(live_feed=live_feed, webcam=webcam, monitor=monitor)
webcam_session_id: str | None = None
webcam_snapshot: dict | None = None
webcam_lock = threading.Lock()


def recording_catalog():
    return RecordingCatalog(ROOT)


def _model_health():
    try:
        spec = selected_teacher(ROOT)
        from .inference_config import load_profiles
        profile_path = ROOT / "configs/inference_profiles.json"
        data = json.loads(profile_path.read_text())
        load_profiles(profile_path)
        return {"status": "ready", "issues": [], "selected_model": spec.version,
                "checkpoint_sha256": spec.sha256,
                "requested_device": data.get("defaults", {}).get("preferred_device", "cpu"),
                "profile": "hybrid_g"}
    except Exception as exc:
        return {"status": "degraded", "issues": [str(exc)], "profile": "hybrid_g"}


@asynccontextmanager
async def lifespan(app):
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
            scheduled_monitor.start()
            yield
        finally:
            scheduled_monitor.stop()
            if live_feed.active or live_feed.connected:
                live_feed.disconnect()
            if webcam.active:
                webcam.stop()
            with monitor.lock:
                active = monitor.active
                if active and monitor.worker and monitor.worker.is_alive():
                    active.cancel.set()
                    monitor.worker.join()


app = FastAPI(title="ClassPulse Studio", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])


def _allowed_upload_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    parsed = urlparse(origin)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return False
    return not request.headers.get("host") or parsed.netloc == request.headers.get("host")


@app.middleware("http")
async def upload_content_length_limit(request: Request, call_next):
    if request.url.path == "/api/recordings/upload" and request.method == "POST":
        if not _allowed_upload_origin(request):
            return JSONResponse({"detail": "Upload origin is not permitted"}, status_code=403)
        try:
            length = int(request.headers.get("content-length", ""))
        except ValueError:
            return JSONResponse({"detail": "Content-Length required for upload"}, status_code=411)
        if length < 0 or length > MAX_RECORDING_BYTES + 65536:
            return JSONResponse({"detail": "Upload exceeds configured size limit"}, status_code=413)
    return await call_next(request)


@app.get("/")
def index():
    return RedirectResponse("/studio", status_code=307)


@app.get("/studio")
@app.get("/studio/upload")
@app.get("/studio/live-feed")
@app.get("/studio/webcam")
@app.get("/classrooms")
@app.get("/classrooms/{item_id}")
@app.get("/timetable")
@app.get("/timetable/{item_id}")
@app.get("/reports")
@app.get("/reports/history")
@app.get("/reports/{item_id}")
@app.get("/lectures/{item_id}")
def studio_spa(item_id: str | None = None):
    return FileResponse(ROOT / "web/studio.html")


@app.get("/static/{asset_name}")
def web_asset(asset_name: str):
    assets = {"tokens.css", "studio.css", "studio.js"}
    if asset_name not in assets:
        raise HTTPException(404, "Asset not found")
    path = ROOT / "web" / asset_name
    return FileResponse(path, media_type="text/javascript" if path.suffix == ".js" else "text/css")


@app.get("/api/health")
def health():
    try:
        with get_engine().connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except Exception as exc:
        raise HTTPException(503, db_error(exc)) from exc
    result = _model_health()
    result.update(database="PostgreSQL", database_status="connected")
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


@app.get("/api/recordings")
def list_recordings():
    return {"recordings": recording_catalog().list()}


@app.get("/api/recordings/{recording_id}")
def recording_details(recording_id: str):
    item = recording_catalog().get(recording_id)
    if not item:
        raise HTTPException(404, "Recording not found")
    return item


@app.post("/api/recordings/upload")
async def upload_recording(request: Request, file: UploadFile = File(...), permitted_local_test: bool = Form(False)):
    if not _allowed_upload_origin(request):
        raise HTTPException(403, "Upload origin is not permitted")
    if not permitted_local_test:
        raise HTTPException(403, "Confirm that this is permitted local test footage before uploading.")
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
    token = UPLOAD_COORDINATOR.begin(catalog.uploads, min(expected, MAX_RECORDING_BYTES),
                                    MIN_FREE_BYTES, max_concurrent=MAX_CONCURRENT_UPLOADS)
    partial = None
    try:
        digest = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(dir=catalog.uploads, prefix=".partial-", delete=False) as out:
            partial = Path(out.name)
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
def validate_recording(recording_id: str, request: Request):
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin != str(request.base_url).rstrip("/")):
        raise HTTPException(403, "Validate recordings from the local dashboard.")
    item = recording_catalog().validate(recording_id)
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
def recording_media(request: Request, media=Depends(open_recording_media)):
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
def import_recording_folder(request: FrameFolderImportRequest):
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
    device: str | None = Field(default=None, pattern=r"^(mps|cpu)$")
    mode: str = Field(default="live", pattern=r"^(live|fast)$")
    lecture_occurrence_id: str | None = None
    recording_offset_seconds: float | None = Field(default=None, ge=-86400, le=86400)


@app.post("/api/monitor", status_code=202)
def start_monitor(request: StartRequest):
    try:
        with webcam_lock:
            if webcam.active or live_feed.active:
                raise RuntimeError("Stop webcam or live feed detection before analyzing an uploaded video.")
            session_id = monitor.start(
                source=request.recording_id,
                device=request.device,
                profile_id="hybrid_g",
                room="Standalone video",
                mode=request.mode,
                lecture_occurrence_id=request.lecture_occurrence_id,
                recording_offset_seconds=request.recording_offset_seconds,
            )
        return {"session_id": session_id, "model_profile": "hybrid_g"}
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ValueError, KeyError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


class WebcamStartRequest(BaseModel):
    camera_label: str | None = None
    lecture_occurrence_id: str | None = None


@app.post("/api/webcam/start", status_code=202)
def start_webcam(request: WebcamStartRequest):
    global webcam_session_id, webcam_snapshot
    with webcam_lock:
        if webcam.active or live_feed.active or (monitor.worker and monitor.worker.is_alive()):
            raise HTTPException(409, "Another inference session is running.")
        identifier = uuid.uuid4().hex
        lecture_context = None
        classroom_id = None
        if request.lecture_occurrence_id:
            found = TimetableRepository().get_occurrence_with_classroom(request.lecture_occurrence_id)
            if not found:
                raise HTTPException(422, "Selected lecture occurrence was not found.")
            occ, cls_row = found
            classroom_id = occ["classroom_id"]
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
        try:
            webcam.start(device="mps", camera_label=request.camera_label)
            StudioRepository().create_analysis(
                identifier,
                None,
                source_type="webcam",
                classroom_id=classroom_id,
                lecture_occurrence_id=request.lecture_occurrence_id,
            )
        except Exception as exc:
            if webcam.active:
                webcam.stop()
            raise HTTPException(503, f"Webcam model could not start: {exc}") from exc
        webcam_session_id = identifier
        webcam_snapshot = dict(session_id=identifier, source_id=None, source_mode="webcam_neural",
            lecture_context=lecture_context,
            lifecycle="RUNNING", duration=0.0, elapsed=0.0, frame_width=None, frame_height=None,
            model_version="E02 + YOLO11n", tracker="ByteTrack + anonymous temporal tracker",
            performance=dict(configuration=dict(profile="hybrid_g", image_size=640, sampling_fps=5),
                             requested_device="mps", actual_device=None, frames_processed=0, dropped_preview_frames=0))
        StudioRepository().save_snapshot(webcam_snapshot)
        return {"session_id": identifier}


@app.post("/api/webcam/{identifier}/frame")
async def webcam_frame(identifier: str, request: Request, seq: int, client_ts: float):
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
        if identifier != webcam_session_id or not webcam.active:
            return {"dropped": True, "seq": seq}
        dets = result["detections"]
        primary = max(dets, key=lambda d: d.get("confidence", 0), default={})
        row = dict(seq=seq, source_frame_index=seq, source_video_seconds=client_ts, elapsed=client_ts,
            frame_width=result["frame_width"], frame_height=result["frame_height"], detections=dets,
            confidence=primary.get("confidence"), confidence_percent=primary.get("confidence_percent"),
            candidate_count=result["candidate_count"], role_confirmed=False,
            teacher_present="unknown", observation_state=result["role_state"], camera_health="healthy")
        repo = StudioRepository()
        repo.append_observations(identifier, [row])
        webcam_snapshot.update(duration=client_ts, elapsed=client_ts,
            frame_width=result["frame_width"], frame_height=result["frame_height"],
            frame=dict(detections=dets, camera_health="healthy"),
            role_decision=dict(status=result["role_state"]))
        webcam_snapshot["performance"].update(frames_processed=result["status"]["frames_analyzed"],
            dropped_preview_frames=result["status"]["dropped_frames"],
            actual_device=dict(teacher=result["status"].get("actual_device_teacher"),
                               person=result["status"].get("actual_device_person")),
            inference_fps=result["status"]["effective_fps"], peak_rss_mb=result["status"]["peak_rss_mb"])
        repo.save_snapshot(webcam_snapshot)
    result["session_id"] = identifier
    return result


@app.post("/api/webcam/{identifier}/stop")
def stop_webcam(identifier: str):
    global webcam_session_id, webcam_snapshot
    with webcam_lock:
        if identifier != webcam_session_id or not webcam.active:
            raise HTTPException(404, "Webcam session is not active")
        webcam.stop()
        webcam_snapshot["lifecycle"] = "COMPLETED"
        StudioRepository().save_snapshot(webcam_snapshot)
        from .analysis_report import generate_report
        generate_report(ROOT, identifier)
        snapshot = webcam_snapshot
        webcam_session_id = None
        webcam_snapshot = None
        return snapshot


class LiveFeedConnectRequest(BaseModel):
    stream_url: str


class LiveFeedStartRequest(BaseModel):
    stream_url: str | None = None
    mode: str = Field(default="live", pattern="^(live|fast)$")
    lecture_occurrence_id: str | None = None


@app.post("/api/live-feed/connect")
def connect_live_feed(request: LiveFeedConnectRequest):
    if live_feed.active or webcam.active or (monitor.worker and monitor.worker.is_alive()):
        raise HTTPException(409, "Stop active inference before connecting a live stream.")
    try:
        return live_feed.connect(request.stream_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ConnectionError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/live-feed/start", status_code=202)
def start_live_feed(request: LiveFeedStartRequest):
    with webcam_lock:
        if live_feed.active or webcam.active or (monitor.worker and monitor.worker.is_alive()):
            raise HTTPException(409, "Another inference session is running.")
        identifier = uuid.uuid4().hex
        try:
            st = live_feed.start(identifier, stream_url=request.stream_url, mode=request.mode, lecture_occurrence_id=request.lecture_occurrence_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ConnectionError as exc:
            raise HTTPException(502, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, f"Live feed model could not start: {exc}") from exc
        return {"session_id": identifier, **st}


@app.post("/api/live-feed/{identifier}/stop")
def stop_live_feed(identifier: str):
    try:
        snapshot = live_feed.stop(identifier)
    except KeyError as exc:
        raise HTTPException(404, "Live feed session is not active") from exc
    return snapshot or {"session_id": identifier, "lifecycle": "COMPLETED"}


@app.post("/api/live-feed/disconnect")
def disconnect_live_feed():
    return live_feed.disconnect()


@app.get("/api/live-feed/status")
def live_feed_status():
    return live_feed.status()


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


@app.get("/api/classrooms")
def list_classrooms():
    return {"classrooms": ClassroomRepository().list_classrooms()}


@app.post("/api/classrooms", status_code=201)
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


@app.put("/api/classrooms/{classroom_id}")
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


@app.delete("/api/classrooms/{classroom_id}")
def delete_classroom(classroom_id: str):
    try:
        ClassroomRepository().delete_classroom(classroom_id)
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc


@app.put("/api/classrooms/{classroom_id}/calibration")
def save_classroom_calibration(classroom_id: str, calibration: dict):
    try:
        return ClassroomRepository().save_calibration(classroom_id, calibration)
    except KeyError as exc:
        raise HTTPException(404, "Classroom not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ScheduleCreateRequest(BaseModel):
    classroom_id: str
    subject: str
    assigned_faculty: str
    schedule_kind: str = Field(default="dated", pattern="^(dated|recurring)$")
    schedule_date: str | None = None
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: str
    end_time: str
    timezone: str = "Asia/Kolkata"


class OccurrenceCreateRequest(BaseModel):
    schedule_id: str
    occurrence_date: str


@app.get("/api/timetable/schedules")
def list_schedules():
    return {"schedules": TimetableRepository().list_schedules()}


@app.post("/api/timetable/schedules", status_code=201)
def create_schedule(request: ScheduleCreateRequest):
    try:
        return TimetableRepository().create_schedule(
            classroom_id=request.classroom_id,
            subject=request.subject,
            assigned_faculty=request.assigned_faculty,
            schedule_kind=request.schedule_kind,
            schedule_date=request.schedule_date,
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


@app.delete("/api/timetable/schedules/{schedule_id}")
def delete_schedule(schedule_id: str):
    try:
        TimetableRepository().delete_schedule(schedule_id)
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Schedule not found") from exc


@app.get("/api/timetable/occurrences")
def list_occurrences():
    return {"occurrences": TimetableRepository().list_occurrences()}


@app.post("/api/timetable/occurrences", status_code=201)
def create_occurrence(request: OccurrenceCreateRequest):
    try:
        return TimetableRepository().create_occurrence_from_schedule(request.schedule_id, request.occurrence_date)
    except KeyError as exc:
        raise HTTPException(404, "Schedule or classroom not found") from exc
    except ValueError as exc:
        code = 409 if "overlapping" in str(exc).lower() else 422
        raise HTTPException(code, str(exc)) from exc


@app.delete("/api/timetable/occurrences/{occurrence_id}")
def delete_occurrence(occurrence_id: str):
    try:
        TimetableRepository().delete_occurrence(occurrence_id)
        return {"deleted": True}
    except KeyError as exc:
        raise HTTPException(404, "Lecture occurrence not found") from exc


@app.get("/api/timetable/occurrences/{occurrence_id}/status")
def occurrence_status(occurrence_id: str):
    st = punctuality_engine.get_occurrence_status(occurrence_id)
    if not st:
        raise HTTPException(404, "Lecture occurrence not found")
    return st


@app.post("/api/timetable/occurrences/{occurrence_id}/finalize")
def finalize_occurrence(occurrence_id: str):
    try:
        return punctuality_engine.finalize_occurrence(occurrence_id)
    except KeyError as exc:
        raise HTTPException(404, "Lecture occurrence not found") from exc


class ExceptionReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(pending_review|confirmed|dismissed)$")
    review_note: str = ""


@app.get("/api/exception-reports")
def list_exception_reports(violation_code: str | None = None, review_status: str | None = None):
    return {
        "reports": ExceptionReportRepository().list_reports(
            violation_code=violation_code or None,
            review_status=review_status or None,
        )
    }


@app.get("/api/exception-reports/{report_id}")
def get_exception_report(report_id: str):
    rep = ExceptionReportRepository().get_report(report_id)
    if not rep:
        raise HTTPException(404, "Exception report not found")
    return rep


@app.post("/api/exception-reports/{report_id}/review")
def review_exception_report(report_id: str, request: ExceptionReviewRequest):
    try:
        return ExceptionReportRepository().review_report(report_id, request.review_status, request.review_note)
    except KeyError as exc:
        raise HTTPException(404, "Exception report not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/exception-reports/{report_id}/download.{extension}")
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


@app.get("/api/lecture-history")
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


@app.get("/api/lecture-history/consolidated.{extension}")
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


@app.get("/api/notifications")
def list_notifications():
    return {"notifications": LectureHistoryRepository().list_notifications()}


@app.get("/api/classrooms/import/template.{extension}")
def classroom_import_template(extension: str):
    ext = extension.lower().strip()
    if ext == "csv":
        data = build_csv_bytes(CLASSROOM_TEMPLATE_HEADERS, CLASSROOM_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="classrooms_template.csv"'})
    if ext == "xlsx":
        data = build_xlsx_bytes(CLASSROOM_TEMPLATE_HEADERS, CLASSROOM_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="classrooms_template.xlsx"'})
    raise HTTPException(404, "Unsupported template format")


@app.post("/api/classrooms/import/preview")
async def preview_classrooms_upload(file: UploadFile = File(...), column_map: str = Form("")):
    try:
        cmap = json.loads(column_map) if column_map.strip() else None
        return preview_classroom_import(file.filename or "upload.csv", await file.read(), column_map=cmap)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/classrooms/import/confirm")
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


@app.get("/api/timetable/import/template.{extension}")
def timetable_import_template(extension: str):
    ext = extension.lower().strip()
    if ext == "csv":
        data = build_csv_bytes(TIMETABLE_TEMPLATE_HEADERS, TIMETABLE_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="timetable_template.csv"'})
    if ext == "xlsx":
        data = build_xlsx_bytes(TIMETABLE_TEMPLATE_HEADERS, TIMETABLE_TEMPLATE_SAMPLE)
        return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="timetable_template.xlsx"'})
    raise HTTPException(404, "Unsupported template format")


@app.post("/api/timetable/import/preview")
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


@app.post("/api/timetable/import/confirm")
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


@app.post("/api/monitor/stop")
def stop_active_monitor():
    if not monitor.active:
        raise HTTPException(404, "No active analysis session")
    return stop_monitor(monitor.active.id)


@app.get("/api/monitor")
def monitor_status():
    return monitor.status()


@app.post("/api/monitor/{identifier}/stop")
def stop_monitor(identifier: str):
    try:
        return monitor.stop(identifier)
    except KeyError as exc:
        raise HTTPException(404, "Unknown analysis session") from exc


@app.get("/api/sessions")
def list_sessions():
    return {"sessions": StudioRepository().list_analyses()}


@app.get("/api/monitor/{identifier}/detections")
def monitor_detections(identifier: str, t: float | None = None, tolerance: float = .75,
                       start: float = 0.0, end: float | None = None, limit: int = 200):
    repo = StudioRepository()
    active = monitor.active
    known = bool(active and active.id == identifier) or repo.analysis_snapshot(identifier) is not None
    if not known:
        raise HTTPException(404, "Unknown analysis session")
    store = DetectionStore()
    if t is not None:
        return {"session_id": identifier, "target_seconds": t, "tolerance": tolerance,
                "total_indexed": store.count(identifier),
                "frame": store.query_nearest(identifier, t, tolerance=tolerance)}
    return {"session_id": identifier, "start": start, "end": end,
            "total_indexed": store.count(identifier),
            "frames": store.query_window(identifier, start=start, end=end, limit=limit)}


@app.post("/api/monitor/{identifier}/export-annotated-mp4")
def export_annotated_mp4(identifier: str):
    from .annotator import FrameAnnotationState, annotate_video_from_states
    repo = StudioRepository()
    sess = (monitor.active.snapshot if monitor.active and monitor.active.id == identifier else repo.analysis_snapshot(identifier))
    if sess is None:
        raise HTTPException(404, "Analysis session not found")
    source_id = sess.get("source_id")
    if not source_id:
        raise HTTPException(409, "Analysis session has no recorded source")
    frames = DetectionStore().query_window(identifier, start=0.0, end=None, limit=20000)
    if not frames:
        raise HTTPException(409, "No indexed observations are available for this session")
    from .calibration import CameraCalibration
    cal_path = ROOT / "configs/calibration.json"
    geometry = CameraCalibration.from_file(cal_path) if cal_path.exists() else None
    duration = float(sess.get("duration_seconds") or frames[-1].get("source_video_seconds") or 30.0)
    states = [FrameAnnotationState(
        timestamp=float(frame.get("source_video_seconds") or 0.0),
        raw_present=str(frame.get("teacher_present") or "N/A"),
        highest_confidence=frame.get("confidence"),
        confidence_color=str(frame.get("confidence_color") or "N/A"),
        camera_health=str(frame.get("camera_health") or "healthy"),
        role_confirmed=bool(frame.get("role_confirmed")),
        confirmed_track_id=None,
        start_status="Standalone video", presence_ratio=0.0, criterion="DETECTION",
        detections=list(frame.get("detections") or []), duration=duration, sampled=True)
        for frame in frames]
    out_path = ROOT / "private-data/outputs" / identifier / "annotated.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    catalog = recording_catalog()
    try:
        with catalog.analysis(source_id) as source:
            source.check_access()
            info = annotate_video_from_states(Path(source.decoder_path), out_path, states,
                                              geometry=geometry, title="ClassPulse Studio")
    except RecordingError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    repo.add_output(identifier, "annotated_mp4", out_path)
    return {"session_id": identifier, "url": f"/api/monitor/{identifier}/annotated-mp4", **info}


@app.get("/api/monitor/{identifier}/annotated-mp4")
def get_annotated_mp4(identifier: str):
    try:
        uuid.UUID(identifier)
    except ValueError as exc:
        raise HTTPException(404, "Analysis session not found") from exc
    path = ROOT / "private-data/outputs" / identifier / "annotated.mp4"
    if not path.is_file():
        raise HTTPException(404, "Annotated MP4 has not been exported")
    return FileResponse(path, media_type="video/mp4", filename="classpulse_annotated.mp4")


@app.get("/api/monitor/{identifier}")
def persisted_status(identifier: str):
    try:
        uuid.UUID(identifier)
    except ValueError:
        raise HTTPException(404, "Analysis session not found")
    if monitor.active and monitor.active.id == identifier:
        return monitor.status()
    live_snap = live_feed.snapshot_for(identifier)
    if live_snap:
        return live_snap
    snapshot = StudioRepository().analysis_snapshot(identifier)
    if not snapshot:
        raise HTTPException(404, "Analysis session not found")
    return snapshot


@app.get("/api/monitor/{identifier}/stream")
async def progressive_stream(identifier: str, request: Request):
    import asyncio
    channel = monitor.channels.get(identifier) or live_feed.channels.get(identifier)
    if channel is None:
        raise HTTPException(404, "No active preview for this session; use saved playback")
    async def events():
        seq = 0
        while not await request.is_disconnected():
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


def report_path(identifier, extension):
    try:
        uuid.UUID(identifier)
    except ValueError:
        raise HTTPException(404,"Analysis session not found")
    name = {"json":"report.json","csv":"observations.csv","pdf":"report.pdf"}.get(extension)
    if not name:
        raise HTTPException(404,"Unknown report format")
    path = ROOT / "private-data/outputs" / identifier / name
    if not path.is_file():
        raise HTTPException(409,"Report is available after completed analysis")
    return path


@app.get("/api/monitor/{identifier}/report")
def analysis_report(identifier: str):
    return json.loads(report_path(identifier,"json").read_text())


@app.get("/api/monitor/{identifier}/report.{extension}")
def download_analysis_report(identifier: str, extension: str):
    path = report_path(identifier,extension)
    return FileResponse(path,filename=path.name,media_type={"json":"application/json","csv":"text/csv","pdf":"application/pdf"}[extension])


@app.get("/api/monitor/{identifier}/evidence/{filename}")
def report_evidence(identifier: str, filename: str):
    folder = report_path(identifier,"json").parent
    if not re.fullmatch(r"evidence-[0-9]{2}\.jpg",filename):
        raise HTTPException(404,"Evidence not found")
    path=folder/filename
    if not path.is_file():
        raise HTTPException(404,"Evidence not found")
    return FileResponse(path,media_type="image/jpeg",headers={"Cache-Control":"private, no-store"})

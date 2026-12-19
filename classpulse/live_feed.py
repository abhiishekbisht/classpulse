"""Real-time RTSP/live-feed inference manager reusing Hybrid G, ByteTrack, and PreviewChannel."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from ipaddress import ip_address, ip_network
from math import isfinite
import logging
import os
from pathlib import Path
import threading
from time import perf_counter, sleep
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlparse, urlunparse

import cv2

from .progressive import PreviewChannel
from .detectors import Frame
from .calibration import CameraCalibration
from .capacity import require_capacity
from .presence import LivePresenceLedger, bind_observation
from .pipeline_errors import PipelineFailure, failure_stage, log_failure, persist, public_error
from .repositories import StudioRepository
from .webcam import WebcamInferenceManager

ALLOWED_STREAM_SCHEMES = {"rtsp", "rtsps", "rtmp", "http", "https"}
logger = logging.getLogger(__name__)


def sanitize_stream_url(url: str, *, include_query: bool = True) -> str:
    """Strip embedded username/password credentials from stream URLs before logging or storing."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parsed.port}" if parsed.port else ""
    if parsed.username is not None or parsed.password is not None:
        netloc = f"***@{host}{port}"
    else:
        netloc = f"{host}{port}"
    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query if include_query else "", ""))


def validate_stream_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Enter an RTSP or live stream address.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ALLOWED_STREAM_SCHEMES or not parsed.hostname:
        raise ValueError("Unsupported stream URL. Use rtsp://, rtsps://, rtmp://, http://, or https://.")
    networks = os.getenv("CLASSPULSE_CAMERA_NETWORKS", "").strip()
    production = os.getenv("CLASSPULSE_ENV", "development").lower() == "production"
    if production or networks:
        try:
            target = ip_address(parsed.hostname)
            allowed = tuple(ip_network(item.strip()) for item in networks.split(",") if item.strip())
        except ValueError as exc:
            raise ValueError("Camera access requires a numeric address in a configured camera network.") from exc
        if not any(target in network for network in allowed):
            raise ValueError("Camera address is outside the configured camera networks.")
        if parsed.scheme.lower() not in {"rtsp", "rtsps", "rtmp"}:
            raise ValueError("Configured camera networks support RTSP, RTSPS and RTMP stream URLs.")
    return raw


def _open_capture(url: str) -> cv2.VideoCapture:
    os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000|rw_timeout;5000000")
    # FFmpeg can include an unredacted camera URL in native connection errors.
    os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
    timeouts = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000]
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, timeouts)
    if cap.isOpened():
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except cv2.error as exc:
            logger.debug("capture_buffer_option_failed error_type=%s", type(exc).__name__)
    return cap


@dataclass
class LiveFeedState:
    connection_state: str = "disconnected"  # disconnected | connecting | connected | reconnecting | no_data
    active: bool = False
    session_id: str | None = None
    sanitized_url: str = ""
    width: int | None = None
    height: int | None = None
    native_fps: float | None = None
    reconnect_attempts: int = 0
    last_error: str | None = None


class LiveFeedManager:
    """Single-worker RTSP/live-feed Hybrid G inference with automatic reconnection and DB persistence."""

    def __init__(self, root: Path, webcam_manager: WebcamInferenceManager | None = None) -> None:
        self.root = root
        self._engine = webcam_manager or WebcamInferenceManager(root)
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._cap: cv2.VideoCapture | None = None
        self._stream_url: str | None = None
        self._state = LiveFeedState()
        self._snapshot: dict[str, Any] | None = None
        self.channels: dict[str, PreviewChannel] = {}

    @property
    def active(self) -> bool:
        with self._lock:
            return self._state.active

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._state.connection_state in {"connected", "reconnecting", "no_data"} and self._stream_url is not None

    def _status_unlocked(self) -> dict[str, Any]:
        return {
            "connection_state": self._state.connection_state,
            "active": self._state.active,
            "session_id": self._state.session_id,
            "sanitized_url": self._state.sanitized_url,
            "width": self._state.width,
            "height": self._state.height,
            "reconnect_attempts": self._state.reconnect_attempts,
            "last_error": self._state.last_error,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_unlocked()

    def snapshot_for(self, identifier: str) -> dict[str, Any] | None:
        with self._lock:
            if self._snapshot and self._snapshot.get("session_id") == identifier:
                return dict(self._snapshot)
        return None

    def connect(self, stream_url: str) -> dict[str, Any]:
        validated = validate_stream_url(stream_url)
        sanitized = sanitize_stream_url(validated, include_query=False)
        with self._lock:
            if self._state.active:
                raise RuntimeError("Stop active live feed analysis before reconnecting.")
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            self._state.connection_state = "connecting"
            self._state.sanitized_url = sanitized
            self._state.last_error = None

        cap = _open_capture(validated)
        ok, frame = (cap.read() if cap.isOpened() else (False, None))
        if not ok or frame is None or frame.size == 0:
            cap.release()
            with self._lock:
                self._stream_url = None
                self._state.connection_state = "disconnected"
                self._state.last_error = f"Could not connect to stream {sanitized}"
            raise ConnectionError(f"Could not connect to live stream {sanitized}")

        h, w = frame.shape[:2]
        capture_property = getattr(cap, "get", None)
        native_fps = float(capture_property(cv2.CAP_PROP_FPS) or 0.) if capture_property else 0.
        with self._lock:
            self._stream_url = validated
            self._cap = cap
            self._state.connection_state = "connected"
            self._state.sanitized_url = sanitized
            self._state.width = int(w)
            self._state.height = int(h)
            self._state.native_fps = native_fps if isfinite(native_fps) and native_fps > 0 else None
            self._state.reconnect_attempts = 0
            self._state.last_error = None
            return self.status()

    def start(
        self, identifier: str, *, stream_url: str | None = None, mode: str = "live",
        lecture_occurrence_id: str | None = None, scheduled_at: datetime | None = None,
    ) -> dict[str, Any]:
        require_capacity()
        started = perf_counter()
        if stream_url:
            validated = validate_stream_url(stream_url)
            if not self.connected or self._stream_url != validated:
                try:
                    self.connect(validated)
                except ConnectionError:
                    if scheduled_at is None:
                        raise
                    with self._lock:
                        self._stream_url = validated
                        self._state.connection_state = "reconnecting"
        with self._lock:
            if self._state.active:
                raise RuntimeError("Live feed analysis is already running.")
            if not self._stream_url:
                raise RuntimeError("Connect to a live stream first.")
            sanitized = self._state.sanitized_url
            channel = PreviewChannel(identifier, mode)
            self.channels = {identifier: channel}
            self._stop_event.clear()
            repo = StudioRepository()
            classroom_id = None
            lecture_context = None
            geometry = None
            if lecture_occurrence_id:
                from .classroom_timetable import TimetableRepository
                found = TimetableRepository().get_occurrence_with_classroom(lecture_occurrence_id)
                if not found:
                    raise ValueError("Selected lecture occurrence was not found.")
                occ_d, cls_d = found
                if occ_d.get("status") == "cancelled":
                    raise ValueError("The selected lecture is cancelled")
                assigned = cls_d.get("camera_stream_url")
                if not assigned:
                    raise ValueError("The scheduled classroom has no assigned stream")
                configured, connected = urlparse(assigned), urlparse(self._stream_url)
                if ((configured.scheme, configured.hostname, configured.port, configured.path, configured.params)
                        != (connected.scheme, connected.hostname, connected.port, connected.path, connected.params)):
                    raise ValueError("The connected stream differs from the classroom's assigned camera")
                classroom_id = occ_d["classroom_id"]
                if cls_d.get("calibration"):
                    geometry = CameraCalibration.from_dict(cls_d["calibration"])
                lecture_context = {
                    "occurrence_id": occ_d["id"],
                    "classroom_id": classroom_id,
                    "room_code": cls_d.get("room_code"),
                    "subject": occ_d["subject"],
                    "assigned_faculty": occ_d["assigned_faculty"],
                    "faculty_role_note": "Timetable metadata only; not a model-verified identity.",
                    "scheduled_start_at": occ_d["scheduled_start_at"],
                    "scheduled_end_at": occ_d["scheduled_end_at"],
                }
            self._presence = LivePresenceLedger()
            wall_now = scheduled_at or datetime.now(timezone.utc)
            if scheduled_at is None:
                started = perf_counter()
            self._schedule_offset = ((wall_now -
                                      datetime.fromisoformat(lecture_context["scheduled_start_at"])).total_seconds()
                                     if lecture_context else 0.)
            self._schedule_synced = -1.
            self._schedule_event = None
            from .punctuality import LecturePunctualityEngine
            self._punctuality = LecturePunctualityEngine() if lecture_context else None
            previous = repo.analysis_snapshot(identifier) if scheduled_at is not None else None
            role_profile = "hybrid_g3" if lecture_context else "hybrid_g"
            if previous:
                role_profile = previous.get("performance", {}).get("configuration", {}).get("profile", "hybrid_g")
            persist(lambda: repo.create_analysis(
                identifier, None, model_profile=role_profile, source_type="live_feed",
                classroom_id=classroom_id, lecture_occurrence_id=lecture_occurrence_id,
            ), session_id=identifier, stage="session_registration")
            elapsed = 0.
            self._next_sequence = 0
            if previous:
                if previous.get("lifecycle") != "RUNNING":
                    raise RuntimeError("This scheduled monitoring job has already finished")
                if previous.get("lecture_context") != lecture_context:
                    raise ValueError("A changed lecture needs a new monitoring job")
                count, self._next_sequence, last_sample = repo.observation_checkpoint(identifier)
                checkpoint = float(previous["elapsed"])
                elapsed = max(checkpoint + .001, last_sample + .001,
                              self._schedule_offset - float(previous["schedule_offset_seconds"]))
                if previous.get("presence_ledger"):
                    self._presence.restore(previous["presence_ledger"], checkpoint)
                self._schedule_offset = float(previous["schedule_offset_seconds"])
                previous.update(observation_count=count, presence_ledger=self._presence.snapshot(elapsed),
                                elapsed=elapsed, duration=elapsed)
            snapshot = {
                "session_id": identifier,
                "source_id": None,
                "source_mode": "live_feed",
                "sanitized_url": sanitized,
                "lecture_context": lecture_context,
                "schedule_offset_seconds": self._schedule_offset,
                "connection_state": self._state.connection_state,
                "reconnect_attempts": 0,
                "lifecycle": "RUNNING",
                "scheduled_monitoring": scheduled_at is not None,
                "duration": 0.0,
                "elapsed": 0.0,
                "frame_width": self._state.width,
                "frame_height": self._state.height,
                "model_version": "E02 + YOLO11n",
                "tracker": "ByteTrack + anonymous temporal tracker",
                "frame": {"detections": [], "camera_health": "healthy"},
                "role_decision": {"status": "accumulating"},
                "performance": {
                    "configuration": {
                        "profile": role_profile, "image_size": 640, "sampling_fps": 5,
                        "native_source_fps": self._state.native_fps, "requested_sampling_fps": 5,
                        "observation_clock": "frame_acquisition", "effective_observation_period": .2,
                    },
                    "requested_device": "mps",
                    "actual_device": None,
                    "frames_processed": 0,
                    "dropped_preview_frames": 0,
                },
            }
            if previous:
                snapshot = dict(previous, connection_state=self._state.connection_state)
            if lecture_context and self._punctuality:
                scheduled_seconds = (datetime.fromisoformat(lecture_context["scheduled_end_at"])
                                     - datetime.fromisoformat(lecture_context["scheduled_start_at"])).total_seconds()
                channel.set_evidence_window(scheduled_seconds, self._schedule_offset, self._punctuality.report_policy)
            self._snapshot = snapshot
            try:
                self._engine.start(device="mps", camera_label=sanitized,
                                   classroom_context=bool(lecture_context), geometry=geometry, role_profile=role_profile)
                self._capture_started_at = started - elapsed
                persist(lambda: repo.save_snapshot(snapshot), session_id=identifier, stage="session_persistence")
                self._state.active = True
                self._state.session_id = identifier
                self._state.reconnect_attempts = 0
                self._state.last_error = None
                self._worker = threading.Thread(target=self._run_loop, args=(identifier, channel), daemon=True)
                self._worker.start()
            except Exception as exc:
                self._fail(identifier, exc, default_stage="camera_start")
                self._worker = None
                self._state.session_id = None
                self._stop_engine(identifier)
                channel.finish("FAILED")
                raise PipelineFailure("camera_start", public_error(exc)) from exc
            return self.status()

    def _sync_lecture(self, identifier, elapsed, ledger, *, final=False):
        if not self._punctuality or not self._snapshot or not self._snapshot.get("lecture_context"):
            return
        engine = self._punctuality
        event = ledger["arrival_at"], ledger["departures"]
        if final or elapsed - self._schedule_synced >= 1 or event != self._schedule_event:
            occurrence_id = self._snapshot["lecture_context"]["occurrence_id"]
            persist(lambda: engine.sync_presence(
                occurrence_id, identifier, ledger, elapsed, offset=self._schedule_offset, final=final,
            ), session_id=identifier, stage="scheduled_punctuality")
            self._schedule_synced, self._schedule_event = elapsed, event

    def _record_no_data(self, repo: StudioRepository, identifier: str, seq: int, elapsed: float, reason: str) -> None:
        row = bind_observation(dict(
            seq=seq, source_frame_index=seq, source_video_seconds=elapsed, elapsed=elapsed,
            frame_width=self._state.width, frame_height=self._state.height,
            detections=[], confidence=None, confidence_percent=None, candidate_count=0, role_confirmed=False,
            teacher_present="unknown", observation_state="no_data", camera_health="no_data",
        ), period=.2)
        self._engine.reset_continuity()
        persist(lambda: repo.append_observations(identifier, [row]),
                session_id=identifier, stage="observation_persistence")
        self._presence.observe(row)
        ledger = self._presence.snapshot(elapsed)
        self._sync_lecture(identifier, elapsed, ledger)
        self.channels[identifier].publish_status(row)
        with self._lock:
            self._state.connection_state = "reconnecting"
            self._state.last_error = reason
            if self._snapshot and self._snapshot.get("session_id") == identifier:
                self._snapshot.update(
                    duration=elapsed,
                    elapsed=elapsed,
                    connection_state="reconnecting",
                    reconnect_attempts=self._state.reconnect_attempts,
                    frame=row, presence_ledger=ledger, observation_count=int(self._snapshot.get("observation_count") or 0)+1,
                    role_decision={"status": "no_data"},
                )
                persist(lambda: repo.save_snapshot(self._snapshot or {}),
                        session_id=identifier, stage="session_persistence")

    def _run_loop(self, identifier: str, channel: PreviewChannel) -> None:
        repo = StudioRepository()
        started_at = self._capture_started_at
        seq = self._next_sequence
        sample_interval = 0.2  # 5 FPS target
        backoff = 1.0
        try:
            while not self._stop_event.is_set():
                tick_start = perf_counter()
                with self._lock:
                    cap = self._cap
                    url = self._stream_url
                skipped = 0
                if cap is None or not cap.isOpened():
                    if not url:
                        break
                    with self._lock:
                        self._state.reconnect_attempts += 1
                    elapsed = perf_counter() - started_at
                    self._record_no_data(repo, identifier, seq, elapsed, "Stream disconnected; reconnecting.")
                    seq += 1
                    new_cap = _open_capture(url)
                    ok, frame = (new_cap.read() if new_cap.isOpened() else (False, None))
                    if ok and frame is not None and frame.size > 0:
                        with self._lock:
                            self._cap = new_cap
                            self._state.connection_state = "connected"
                            self._state.last_error = None
                        backoff = 1.0
                    else:
                        new_cap.release()
                        self._stop_event.wait(backoff)
                        backoff = min(8.0, backoff * 2.0)
                        continue
                else:
                    # Flush up to 2 stale buffered frames before decoding latest frame
                    for _ in range(2):
                        skipped += int(bool(cap.grab()))
                    ok, frame = cap.read()
                    if not ok or frame is None or frame.size == 0:
                        cap.release()
                        with self._lock:
                            self._cap = None
                        continue

                elapsed = perf_counter() - started_at
                try:
                    result = self._engine.process_bgr_frame(frame, client_ts=elapsed, seq=seq)
                except Exception as exc:
                    raise PipelineFailure("camera_inference", "Live frame inference failed") from exc

                if not result.get("dropped"):
                    row = result["observation_row"]
                    row["observation"]["intentionally_skipped_frames"] = skipped
                    persist(lambda: repo.append_observations(identifier, [row]),
                            session_id=identifier, stage="observation_persistence")
                    self._presence.observe(row)
                    ledger = self._presence.snapshot(elapsed)
                    self._sync_lecture(identifier, elapsed, ledger)
                    channel.publish(Frame(identifier=seq, timestamp=elapsed, image=frame, source_pts_seconds=elapsed), row, elapsed)
                    with self._lock:
                        self._state.connection_state = "connected"
                        self._state.width = result["frame_width"]
                        self._state.height = result["frame_height"]
                        self._state.last_error = None
                        if self._snapshot and self._snapshot.get("session_id") == identifier:
                            self._snapshot.update(
                                duration=elapsed,
                                elapsed=elapsed,
                                connection_state="connected",
                                reconnect_attempts=self._state.reconnect_attempts,
                                frame_width=result["frame_width"],
                                frame_height=result["frame_height"],
                                frame=row, presence_ledger=ledger, observation_count=int(self._snapshot.get("observation_count") or 0)+1,
                                role_decision={"status": row["observation_state"]},
                            )
                            self._snapshot["performance"].update(
                                frames_processed=result["status"]["frames_analyzed"],
                                dropped_preview_frames=channel.dropped_frames,
                                actual_device={
                                    "teacher": result["status"].get("actual_device_teacher"),
                                    "person": result["status"].get("actual_device_person"),
                                },
                                inference_fps=result["status"]["effective_fps"],
                                peak_rss_mb=result["status"]["peak_rss_mb"],
                            )
                            persist(lambda: repo.save_snapshot(self._snapshot or {}),
                                    session_id=identifier, stage="session_persistence")
                seq += 1
                remaining = sample_interval - (perf_counter() - tick_start)
                if remaining > 0:
                    self._stop_event.wait(remaining)
        except Exception as exc:
            self._fail(identifier, exc, default_stage="live_monitoring")
            channel.finish("FAILED")
        finally:
            self._stop_engine(identifier)

    def _stop_engine(self, identifier: str) -> None:
        if self._engine.active:
            try:
                self._engine.stop()
            except Exception as exc:
                log_failure(identifier, "camera_cleanup", exc)

    def _fail(self, identifier: str, exc: Exception, *, default_stage: str) -> None:
        stage = failure_stage(exc, default_stage)
        log_failure(identifier, stage, exc)
        with self._lock:
            self._state.active = False
            self._state.last_error = public_error(exc)
            if self._snapshot:
                self._snapshot.update(lifecycle="FAILED", report_ready=False, report_status="failed",
                                      report_error=public_error(exc), failure_stage=stage)
                snapshot = dict(self._snapshot)
            else:
                return
        try:
            persist(lambda: StudioRepository().save_snapshot(snapshot),
                    session_id=identifier, stage="failed_status_persistence")
        except PipelineFailure as persist_error:
            log_failure(identifier, "failed_status_persistence", persist_error)

    def stop(self, identifier: str | None = None, *, suspend: bool = False,
             finalized_at: datetime | None = None) -> dict[str, Any] | None:
        with self._lock:
            if identifier is not None and self._state.session_id != identifier:
                raise KeyError("Live feed session is not active")
            if not self._state.active and self._worker is None:
                return dict(self._snapshot) if self._snapshot else None
            active_id = self._state.session_id
            worker = self._worker
            channel = self.channels.get(active_id) if active_id else None
            self._stop_event.set()

        if worker and worker.is_alive():
            worker.join(timeout=5.0)
        if worker and worker.is_alive():
            raise RuntimeError("Live worker is still stopping; retry after the capture closes")

        with self._lock:
            snapshot = dict(self._snapshot) if self._snapshot else None
        if active_id and snapshot and not suspend and snapshot.get("lifecycle") != "FAILED":
            try:
                elapsed = snapshot["elapsed"]
                ledger = self._presence.snapshot(elapsed)
                snapshot.update(lifecycle="FINALIZING", presence_ledger=ledger, analysis_complete=True,
                                report_status="generating", report_ready=False,
                                expected_observation_count=snapshot.get("observation_count", 0))
                context = snapshot.get("lecture_context")
                final = bool(context and (finalized_at or datetime.now(timezone.utc))
                             >= datetime.fromisoformat(context["scheduled_end_at"]))
                snapshot["finalize_scheduled"] = final
                staged = snapshot
                persist(lambda: StudioRepository().save_snapshot(staged),
                        session_id=active_id, stage="session_persistence")
                with self._lock:
                    self._snapshot = snapshot
                if channel:
                    channel.flush()
                from .report_completion import complete_analysis_report
                snapshot = complete_analysis_report(
                    self.root, active_id, channel,
                    finish_source=lambda: self._sync_lecture(active_id, elapsed, ledger, final=final),
                )
                with self._lock:
                    self._snapshot = snapshot
            except Exception as exc:
                self._fail(active_id, exc, default_stage="report_generation")
                with self._lock:
                    snapshot = dict(self._snapshot) if self._snapshot else None
        if channel:
            channel.finish(snapshot.get("lifecycle", "FAILED") if snapshot else "FAILED")
        with self._lock:
            self._state.active = False
            self._state.session_id = None
            self._worker = None
            self._state.connection_state = "connected" if self._cap is not None and self._cap.isOpened() else "disconnected"
        return snapshot

    def disconnect(self) -> dict[str, Any]:
        if self.active or self._worker is not None:
            self.stop()
        with self._lock:
            self._stop_event.set()
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            self._stream_url = None
            self._state = LiveFeedState(connection_state="disconnected")
            return self.status()

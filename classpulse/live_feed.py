"""Real-time RTSP/live-feed inference manager reusing Hybrid G, ByteTrack, and PreviewChannel."""
from __future__ import annotations

from dataclasses import dataclass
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
from .repositories import StudioRepository
from .webcam import WebcamInferenceManager

ALLOWED_STREAM_SCHEMES = {"rtsp", "rtsps", "rtmp", "http", "https"}


def sanitize_stream_url(url: str) -> str:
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
    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, ""))


def validate_stream_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Enter an RTSP or live stream address.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ALLOWED_STREAM_SCHEMES or not parsed.hostname:
        raise ValueError("Unsupported stream URL. Use rtsp://, rtsps://, rtmp://, http://, or https://.")
    return raw


def _open_capture(url: str) -> cv2.VideoCapture:
    os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000|rw_timeout;5000000")
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(url)
    if cap.isOpened():
        for prop, val in (
            (cv2.CAP_PROP_BUFFERSIZE, 1),
            (getattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC", -1), 5000),
            (getattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC", -1), 5000),
        ):
            if prop >= 0:
                try:
                    cap.set(prop, val)
                except Exception:
                    pass
    return cap


@dataclass
class LiveFeedState:
    connection_state: str = "disconnected"  # disconnected | connecting | connected | reconnecting | no_data
    active: bool = False
    session_id: str | None = None
    sanitized_url: str = ""
    width: int | None = None
    height: int | None = None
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
        sanitized = sanitize_stream_url(validated)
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
        with self._lock:
            self._stream_url = validated
            self._cap = cap
            self._state.connection_state = "connected"
            self._state.sanitized_url = sanitized
            self._state.width = int(w)
            self._state.height = int(h)
            self._state.reconnect_attempts = 0
            self._state.last_error = None
            return self.status()

    def start(self, identifier: str, *, stream_url: str | None = None, mode: str = "live", lecture_occurrence_id: str | None = None) -> dict[str, Any]:
        if stream_url:
            validated = validate_stream_url(stream_url)
            if not self.connected or self._stream_url != validated:
                self.connect(validated)
        with self._lock:
            if self._state.active:
                raise RuntimeError("Live feed analysis is already running.")
            if not self._stream_url:
                raise RuntimeError("Connect to a live stream first.")
            sanitized = self._state.sanitized_url
            self._engine.start(device="mps", camera_label=sanitized)
            channel = PreviewChannel(identifier, mode)
            self.channels = {identifier: channel}
            self._stop_event.clear()
            self._state.active = True
            self._state.session_id = identifier
            self._state.connection_state = "connected"
            self._state.reconnect_attempts = 0
            self._state.last_error = None

            repo = StudioRepository()
            classroom_id = None
            lecture_context = None
            if lecture_occurrence_id:
                from .classroom_timetable import TimetableRepository
                found = TimetableRepository().get_occurrence_with_classroom(lecture_occurrence_id)
                if not found:
                    raise ValueError("Selected lecture occurrence was not found.")
                occ_d, cls_d = found
                classroom_id = occ_d["classroom_id"]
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
            repo.create_analysis(
                identifier,
                None,
                model_profile="hybrid_g",
                source_type="live_feed",
                classroom_id=classroom_id,
                lecture_occurrence_id=lecture_occurrence_id,
            )
            snapshot = {
                "session_id": identifier,
                "source_id": None,
                "source_mode": "live_feed",
                "sanitized_url": sanitized,
                "lecture_context": lecture_context,
                "connection_state": "connected",
                "reconnect_attempts": 0,
                "lifecycle": "RUNNING",
                "duration": 0.0,
                "elapsed": 0.0,
                "frame_width": self._state.width,
                "frame_height": self._state.height,
                "model_version": "E02 + YOLO11n",
                "tracker": "ByteTrack + anonymous temporal tracker",
                "frame": {"detections": [], "camera_health": "healthy"},
                "role_decision": {"status": "accumulating"},
                "performance": {
                    "configuration": {"profile": "hybrid_g", "image_size": 640, "sampling_fps": 5},
                    "requested_device": "mps",
                    "actual_device": None,
                    "frames_processed": 0,
                    "dropped_preview_frames": 0,
                },
            }
            self._snapshot = snapshot
            repo.save_snapshot(snapshot)
            self._worker = threading.Thread(target=self._run_loop, args=(identifier, channel), daemon=True)
            self._worker.start()
            return self.status()

    def _record_no_data(self, repo: StudioRepository, identifier: str, seq: int, elapsed: float, reason: str) -> None:
        row = {
            "seq": seq,
            "source_frame_index": seq,
            "source_video_seconds": elapsed,
            "elapsed": elapsed,
            "frame_width": self._state.width,
            "frame_height": self._state.height,
            "detections": [],
            "confidence": None,
            "confidence_percent": None,
            "candidate_count": 0,
            "role_confirmed": False,
            "teacher_present": "unknown",
            "observation_state": "no_data",
            "camera_health": "no_data",
        }
        repo.append_observations(identifier, [row])
        if self._snapshot and self._snapshot.get("lecture_context"):
            from datetime import datetime, timezone
            from .punctuality import LecturePunctualityEngine
            try:
                LecturePunctualityEngine().record_observation(
                    self._snapshot["lecture_context"]["occurrence_id"],
                    observed_at=datetime.now(timezone.utc),
                    camera_health="no_data",
                    observation_state="no_data",
                    session_id=identifier,
                )
            except Exception:
                pass
        with self._lock:
            self._state.connection_state = "reconnecting"
            self._state.last_error = reason
            if self._snapshot and self._snapshot.get("session_id") == identifier:
                self._snapshot.update(
                    duration=elapsed,
                    elapsed=elapsed,
                    connection_state="reconnecting",
                    reconnect_attempts=self._state.reconnect_attempts,
                    frame={"detections": [], "camera_health": "no_data"},
                    role_decision={"status": "no_data"},
                )
                repo.save_snapshot(self._snapshot)

    def _run_loop(self, identifier: str, channel: PreviewChannel) -> None:
        repo = StudioRepository()
        started_at = perf_counter()
        seq = 0
        sample_interval = 0.2  # 5 FPS target
        backoff = 1.0
        try:
            while not self._stop_event.is_set():
                tick_start = perf_counter()
                with self._lock:
                    cap = self._cap
                    url = self._stream_url
                if cap is None or not cap.isOpened():
                    if not url:
                        break
                    with self._lock:
                        self._state.reconnect_attempts += 1
                    elapsed = round(perf_counter() - started_at, 3)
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
                        cap.grab()
                    ok, frame = cap.read()
                    if not ok or frame is None or frame.size == 0:
                        cap.release()
                        with self._lock:
                            self._cap = None
                        continue

                elapsed = round(perf_counter() - started_at, 3)
                try:
                    result = self._engine.process_bgr_frame(frame, client_ts=elapsed, seq=seq)
                except Exception as exc:
                    with self._lock:
                        self._state.last_error = str(exc)
                    self._stop_event.wait(0.2)
                    continue

                if not result.get("dropped"):
                    dets = result["detections"]
                    primary = max(dets, key=lambda d: d.get("confidence", 0), default={})
                    row = {
                        "seq": seq,
                        "source_frame_index": seq,
                        "source_video_seconds": elapsed,
                        "elapsed": elapsed,
                        "frame_width": result["frame_width"],
                        "frame_height": result["frame_height"],
                        "detections": dets,
                        "confidence": primary.get("confidence"),
                        "confidence_percent": primary.get("confidence_percent"),
                        "candidate_count": result["candidate_count"],
                        "role_confirmed": False,
                        "teacher_present": "unknown",
                        "observation_state": result["role_state"],
                        "camera_health": "healthy",
                    }
                    repo.append_observations(identifier, [row])
                    channel.publish(Frame(identifier=seq, timestamp=elapsed, image=frame, source_pts_seconds=elapsed), row, elapsed)
                    if self._snapshot and self._snapshot.get("lecture_context"):
                        from datetime import datetime, timezone
                        from .punctuality import LecturePunctualityEngine
                        try:
                            LecturePunctualityEngine().record_observation(
                                self._snapshot["lecture_context"]["occurrence_id"],
                                observed_at=datetime.now(timezone.utc),
                                camera_health="healthy",
                                observation_state=row["observation_state"],
                                role_confirmed=bool(row["role_confirmed"]),
                                candidate_count=int(row["candidate_count"]),
                                detections=dets,
                                frame_width=result["frame_width"],
                                frame_height=result["frame_height"],
                                session_id=identifier,
                            )
                        except Exception:
                            pass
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
                                frame={"detections": dets, "camera_health": "healthy"},
                                role_decision={"status": result["role_state"]},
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
                            repo.save_snapshot(self._snapshot)
                seq += 1
                remaining = sample_interval - (perf_counter() - tick_start)
                if remaining > 0:
                    self._stop_event.wait(remaining)
        finally:
            if self._engine.active:
                self._engine.stop()

    def stop(self, identifier: str | None = None) -> dict[str, Any] | None:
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

        if channel is not None:
            channel.flush()
            channel.finish("COMPLETED")

        snapshot_out: dict[str, Any] | None = None
        if active_id:
            with self._lock:
                if self._snapshot and self._snapshot.get("session_id") == active_id:
                    self._snapshot["lifecycle"] = "COMPLETED"
                    StudioRepository().save_snapshot(self._snapshot)
                    snapshot_out = dict(self._snapshot)
            from .analysis_report import generate_report
            generate_report(self.root, active_id, channel=channel)

        with self._lock:
            self._state.active = False
            self._state.session_id = None
            self._worker = None
            if self._cap is not None and self._cap.isOpened():
                self._state.connection_state = "connected"
            else:
                self._state.connection_state = "disconnected"
        return snapshot_out

    def disconnect(self) -> dict[str, Any]:
        if self.active:
            try:
                self.stop()
            except Exception:
                pass
        with self._lock:
            self._stop_event.set()
            if self._cap is not None:
                self._cap.release()
                self._cap = None
            self._stream_url = None
            self._state = LiveFeedState(connection_state="disconnected")
            return self.status()

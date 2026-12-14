"""Real-time local webcam inference worker using the production Hybrid G pipeline.

Frames are processed in-memory using a bounded 1-slot buffer (outdated frames
are discarded rather than queued). No webcam frames are recorded or stored
to disk, no facial recognition is performed, and confirmed teacher status is
never claimed from bare webcam input without classroom context.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import resource
import threading
from time import perf_counter
from typing import Any

import cv2
import numpy as np

from .detectors import Frame, LocalDetector, ModelSpec
from .intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from .registry import selected_teacher
from .tracking import (
    Detection,
    TrackManager,
    TrackingConfig,
    UltralyticsByteTrackAdapter,
    deduplicate_detections,
    intersection_over_union,
)


@dataclass
class WebcamMetrics:
    frames_received: int = 0
    frames_analyzed: int = 0
    dropped_frames: int = 0
    last_latency_ms: float = 0.0
    mean_latency_ms: float = 0.0
    effective_fps: float = 0.0
    peak_rss_mb: float = 0.0
    actual_device_teacher: str | None = None
    actual_device_person: str | None = None
    _latency_sum_ms: float = field(default=0.0, repr=False)
    _started_at: float = field(default_factory=perf_counter, repr=False)


class WebcamInferenceManager:
    """Single-worker bounded Hybrid G inference manager for local webcam frames."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._active = False
        self._device_label: str | None = None
        self._requested_device: str = "mps"
        self._teacher_detector: Any = None
        self._person_detector: Any = None
        self._bytetrack: UltralyticsByteTrackAdapter | None = None
        self._tracker: TrackManager | None = None
        self._intel: TeacherIntelligence | None = None
        self._metrics = WebcamMetrics()
        self._frame_seq = 0
        self._in_flight = False

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    def _load_role_config(self) -> RoleIntelligenceConfig:
        role_path = self.root / "configs" / "role_intelligence_profiles.json"
        data = json.loads(role_path.read_text(encoding="utf-8"))
        cfg = data["profiles"].get("hybrid_g") or data["profiles"]["temporal_spatial"]
        return RoleIntelligenceConfig(**cfg)

    def _ensure_detectors(self, requested_device: str) -> None:
        if self._teacher_detector is None:
            t_spec = selected_teacher(self.root)
            self._teacher_detector = LocalDetector(
                t_spec,
                threshold=0.35,
                device=requested_device,
                candidate_threshold=0.10,
                resolution=640,
                nms_iou=0.70,
            )
        if self._person_detector is None:
            p_weights = self.root / "artifacts" / "models" / "yolo11n.pt"
            if p_weights.is_file():
                p_spec = ModelSpec("yolo11n_person", "1.0", "ultralytics", p_weights, "person", None, "detect", class_id=0)
                self._person_detector = LocalDetector(
                    p_spec,
                    threshold=0.25,
                    device=requested_device,
                    candidate_threshold=0.25,
                    resolution=640,
                    nms_iou=0.70,
                )

    def start(
        self,
        *,
        device: str = "mps",
        camera_label: str | None = None,
        teacher_detector: Any = None,
        person_detector: Any = None,
    ) -> dict[str, Any]:
        if device not in {"mps", "cpu"}:
            raise ValueError("Choose MPS or CPU explicitly for local webcam inference.")
        with self._lock:
            self._requested_device = device
            self._device_label = camera_label or "default"
            if teacher_detector is not None:
                self._teacher_detector = teacher_detector
            if person_detector is not None:
                self._person_detector = person_detector
            self._ensure_detectors(device)
            self._bytetrack = UltralyticsByteTrackAdapter(
                track_high_thresh=0.35,
                track_low_thresh=0.10,
                new_track_thresh=0.25,
                track_buffer=30,
                match_thresh=0.85,
            )
            self._tracker = TrackManager(
                config=TrackingConfig(
                    association_iou=0.35,
                    high_confidence_threshold=0.22,
                    occlusion_tolerance_seconds=3.0,
                )
            )
            self._intel = TeacherIntelligence(config=self._load_role_config())
            self._metrics = WebcamMetrics()
            self._frame_seq = 0
            self._in_flight = False
            self._active = True
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._infer_lock:
            with self._lock:
                self._active = False
                self._bytetrack = None
                self._tracker = None
                self._intel = None
                self._in_flight = False
                result = self.status()
            for detector in (self._teacher_detector, self._person_detector):
                close = getattr(detector, 'close', None)
                if close:
                    close()
            self._teacher_detector = None
            self._person_detector = None
            return result

    def status(self) -> dict[str, Any]:
        return {
            "active": self._active,
            "camera_label": self._device_label,
            "requested_device": self._requested_device,
            "actual_device_teacher": self._metrics.actual_device_teacher,
            "actual_device_person": self._metrics.actual_device_person,
            "frames_received": self._metrics.frames_received,
            "frames_analyzed": self._metrics.frames_analyzed,
            "dropped_frames": self._metrics.dropped_frames,
            "last_latency_ms": round(self._metrics.last_latency_ms, 2),
            "mean_latency_ms": round(self._metrics.mean_latency_ms, 2),
            "effective_fps": round(self._metrics.effective_fps, 2),
            "peak_rss_mb": round(self._metrics.peak_rss_mb, 2),
        }

    def process_jpeg_bytes(self, jpeg_bytes: bytes, *, client_ts: float | None = None, seq: int | None = None) -> dict[str, Any]:
        with self._lock:
            if not self._active:
                raise RuntimeError("Webcam inference session is not active.")
            self._metrics.frames_received += 1
            if self._in_flight:
                self._metrics.dropped_frames += 1
                return {
                    "dropped": True,
                    "seq": seq,
                    "client_ts": client_ts,
                    "status": self.status(),
                }
            self._in_flight = True

        try:
            arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None or bgr.size == 0:
                raise ValueError("Invalid webcam JPEG frame.")
            return self.process_bgr_frame(bgr, client_ts=client_ts, seq=seq)
        finally:
            with self._lock:
                self._in_flight = False

    def process_bgr_frame(self, bgr: np.ndarray, *, client_ts: float | None = None, seq: int | None = None) -> dict[str, Any]:
        with self._infer_lock:
            if not self._active or self._tracker is None or self._bytetrack is None or self._intel is None:
                raise RuntimeError("Webcam inference session is not active.")
            t0 = perf_counter()
            h, w = bgr.shape[:2]
            fid = self._frame_seq
            self._frame_seq += 1
            ts = float(client_ts) if client_ts is not None else round(fid * 0.2, 4)
            frm = Frame(identifier=fid, timestamp=max(0.0, ts), image=bgr, source_pts_seconds=max(0.0, ts))

            t_preds = self._teacher_detector.predict(frm) if self._teacher_detector is not None else []
            p_preds = self._person_detector.predict(frm) if self._person_detector is not None else []

            dets = deduplicate_detections(
                [
                    Detection(ts, tuple(pr.box), float(pr.confidence), role="teacher_candidate", role_eligible=float(pr.confidence) >= 0.35)
                    for pr in t_preds
                    if float(pr.confidence) >= 0.10
                ],
                iou_threshold=0.45,
            )
            dets = self._bytetrack.update(dets, image=bgr)
            tracked = self._tracker.update(dets, timestamp=ts)

            ev_list = [
                CandidateEvidence(
                    track_id=tr.track_id,
                    timestamp=ts,
                    detector_confidence=tr.observations[-1].confidence,
                    teaching_zone=False,  # Bare webcam has no calibrated classroom teaching zone
                    at_front_of_room=False,
                    role_hint=0.5 if p_preds else 0.0,
                    spatial_hint=0.0,
                    contradictory=False,
                    competing=len(tracked) > 1,
                )
                for tr in tracked
            ]
            dec = self._intel.update(ts, ev_list)

            ui_detections: list[dict[str, Any]] = []
            matched_person_indices: set[int] = set()
            for tr in tracked:
                obs = tr.observations[-1]
                for pidx, pr in enumerate(p_preds):
                    if intersection_over_union(obs.box, tuple(pr.box)) >= 0.30:
                        matched_person_indices.add(pidx)
                ui_detections.append({
                    "track_id": tr.track_id,
                    "box_xyxy": [round(float(v), 2) for v in obs.box],
                    "confidence": round(float(obs.confidence), 4),
                    "confidence_percent": round(float(obs.confidence) * 100.0, 1),
                    "kind": "teacher_candidate",
                    "role_confirmed": False,  # Never claim confirmed teacher from bare webcam without classroom context
                })

            for pidx, pr in enumerate(p_preds):
                if pidx in matched_person_indices:
                    continue
                ui_detections.append({
                    "track_id": None,
                    "box_xyxy": [round(float(v), 2) for v in pr.box],
                    "confidence": round(float(pr.confidence), 4),
                    "confidence_percent": round(float(pr.confidence) * 100.0, 1),
                    "kind": "other_person",
                    "role_confirmed": False,
                })

            latency_ms = (perf_counter() - t0) * 1000.0
            self._metrics.frames_analyzed += 1
            self._metrics.last_latency_ms = latency_ms
            self._metrics._latency_sum_ms += latency_ms
            self._metrics.mean_latency_ms = self._metrics._latency_sum_ms / self._metrics.frames_analyzed
            elapsed = max(1e-3, perf_counter() - self._metrics._started_at)
            self._metrics.effective_fps = self._metrics.frames_analyzed / elapsed
            self._metrics.peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
            self._metrics.actual_device_teacher = getattr(self._teacher_detector, "actual_device", None)
            self._metrics.actual_device_person = getattr(self._person_detector, "actual_device", None)

            candidate_count = sum(1 for d in ui_detections if d["kind"] == "teacher_candidate")
            person_count = max(len(p_preds), candidate_count)
            role_state = "candidate_uncertain" if candidate_count > 0 else ("person_only" if person_count > 0 else "none")
            return {
                "dropped": False,
                "seq": seq,
                "client_ts": client_ts,
                "frame_width": w,
                "frame_height": h,
                "detections": ui_detections,
                "candidate_count": candidate_count,
                "person_count": person_count,
                "role_state": role_state,
                "intelligence_status": dec.status,
                "status": self.status(),
            }

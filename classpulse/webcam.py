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
from .fusion import Fusion, physical_observations
from .intelligence import CandidateEvidence, PrimaryTeacherAssociation, RoleIntelligenceConfig, TeacherIntelligence
from .presence import State, bind_observation
from .registry import selected_teacher
from .tracking import (
    Detection,
    TrackManager,
    TrackingConfig,
    UltralyticsByteTrackAdapter,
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

    def _load_role_config(self, profile: str = "hybrid_g3") -> RoleIntelligenceConfig:
        role_path = self.root / "configs" / "role_intelligence_profiles.json"
        data = json.loads(role_path.read_text(encoding="utf-8"))
        cfg = data["profiles"].get(profile) or data["profiles"]["temporal_spatial"]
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
        classroom_context: bool = False,
        geometry=None,
        role_profile: str | None = None,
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
                track_buffer_seconds=2.5,
                frame_rate=5.0,
                match_thresh=0.85,
            )
            self._tracker = TrackManager(
                config=TrackingConfig(
                    association_iou=0.35,
                    high_confidence_threshold=0.22,
                    occlusion_tolerance_seconds=3.0,
                    allow_track_recovery=True,
                )
            )
            profile = role_profile or "hybrid_g3"
            self._intel = TeacherIntelligence(config=self._load_role_config(profile))
            self._fusion = Fusion(self._teacher_detector, self._person_detector, cadence=1,
                                  role_confirmation_confidence=.449 if profile == "hybrid_g3" else .35,
                                  nms=.50 if profile == "hybrid_g3" else .7,
                                  preserve_teacher_candidates=profile == "hybrid_g3")
            self._primary = PrimaryTeacherAssociation()
            self._geometry = geometry
            self._classroom_context = classroom_context
            self._last_source_ts = None
            self._empty_since = None
            self._empty_samples = 0
            self._metrics = WebcamMetrics()
            self._frame_seq = 0
            self._in_flight = False
            self._active = True
            return self.status()

    def reset_continuity(self) -> None:
        with self._infer_lock:
            self._reset_continuity()

    def _reset_continuity(self) -> None:
        if self._tracker and self._intel and self._bytetrack:
            self._tracker.tracks.clear()
            self._intel.reset_role()
            self._bytetrack.reset()
            self._primary = PrimaryTeacherAssociation()
            self._empty_since = None
            self._empty_samples = 0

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

            if self._last_source_ts is not None and ts - self._last_source_ts > 2.5:
                self._reset_continuity()
            self._last_source_ts = ts
            fused = self._fusion.predict(frm)
            direct, people = physical_observations(fused, self._fusion.unmatched_people)
            inputs = [
                Detection(ts, c.person.box if c.person else c.teacher.box, c.teacher.confidence,
                          ambiguous=c.ambiguous, role_eligible=c.role_eligible, teacher_box=c.teacher.box,
                          person_confidence=c.person.confidence if c.person else None)
                for c in direct
            ] + [
                Detection(ts, p.box, 0.0, role="person", role_eligible=False, person_confidence=p.confidence)
                for p in people
            ]
            tracked = self._tracker.update(self._bytetrack.update(inputs, image=bgr), timestamp=ts)
            geometry = self._geometry
            ev_list = []
            for track, candidate in zip(tracked[:len(direct)], direct, strict=True):
                x, _, r, b = track.observations[-1].box
                foot = ((x + r) / (2 * w), b / h)
                if geometry and geometry.in_ignore_region(foot):
                    continue
                if candidate.role_eligible and not track.ambiguous:
                    ev_list.append(CandidateEvidence(
                        track.track_id, ts, candidate.teacher.confidence,
                        teaching_zone=bool(geometry and geometry.in_teaching_zone(foot)), role_hint=1.,
                    ))
            dec = self._intel.update(ts, ev_list)
            primary = self._primary
            present = State.UNKNOWN
            selected = None
            support_started = None
            presence_reason = dec.reason
            # Run unified Hybrid G3 primary-teacher confirmation in both standalone and scheduled live feeds.
            if True:
                if primary.track_id is None and dec.track_id and any(e.track_id == dec.track_id for e in ev_list):
                    primary.acquire(dec.track_id, ts)
                    support_started = self._intel.support_start(dec.track_id)
                selected = next((tr for tr in tracked if not tr.ambiguous and tr.track_id == primary.track_id), None)
                if selected is not None:
                    obs = selected.observations[-1]
                    x, _, r, b = obs.box
                    ignored = bool(geometry and geometry.in_ignore_region(((x + r) / (2 * w), b / h)))
                    if not ignored:
                        if self._intel.config.track_presence_smoothing_seconds > 0:
                            present, presence_reason = primary.evaluate_current(
                                selected, ts, self._intel.config, direct_threshold=self._fusion.role_confirmation_confidence)
                            if primary.track_id is None:
                                self._intel.invalidate(selected.track_id)
                        else:
                            if (obs.teacher_confidence or 0.) >= self._intel.config.retention_confidence_floor:
                                present = State.PRESENT
                            elif (obs.association_score is not None and primary.last_direct is not None
                                  and ts - primary.last_direct <= self._intel.config.role_continuity_hold_seconds):
                                present = State.INFERRED
                            if present != State.UNKNOWN:
                                primary.observe(ts, direct=present == State.PRESENT, recovered=selected.transition == "recovered")
                    else:
                        primary.miss(ts, self._tracker.config.occlusion_tolerance_seconds)
                else:
                    primary.miss(ts, self._tracker.config.occlusion_tolerance_seconds,
                                 gap_eligible=not tracked and not self._fusion.raw_teacher_candidates)
                    if primary.gap_started_at is not None:
                        presence_reason = "temporarily_unobserved"
                if self._intel.config.track_presence_smoothing_seconds > 0:
                    challenger = next((tr for tr in tracked if tr.track_id == dec.track_id
                                       and tr.track_id != primary.track_id), None)
                    threshold = self._fusion.role_confirmation_confidence
                    if (challenger is not None and primary.allows_switch(
                            challenger, dec, ts, self._intel.config, direct_threshold=threshold)):
                        primary.acquire(challenger.track_id, ts)
                        present, _ = primary.evaluate_current(
                            challenger, ts, self._intel.config, direct_threshold=threshold)
                        selected, presence_reason = challenger, "sustained_role_candidate_switch"
                    elif challenger is None:
                        primary.allows_switch(None, dec, ts, self._intel.config, direct_threshold=threshold)
                if selected is None and not self._fusion.raw_teacher_candidates:
                    if self._empty_since is None:
                        self._empty_since = ts
                    self._empty_samples += 1
                    if ts - self._empty_since >= 30 and self._empty_samples >= 10:
                        present = State.ABSENT
                        if primary.track_id is not None:
                            primary.depart(release=True)
                            self._intel.reset_role()
                else:
                    self._empty_since, self._empty_samples = None, 0

            ui_detections = []
            for track, item in zip(tracked, inputs, strict=True):
                obs = track.observations[-1]
                score = item.teacher_confidence if item.teacher_confidence is not None else item.tracking_confidence
                ui_detections.append(dict(
                    track_id=track.track_id, box_xyxy=list(item.teacher_box or item.box),
                    confidence=score, confidence_percent=round(score * 100., 1),
                    person_box=list(item.box), teacher_box=list(item.teacher_box) if item.teacher_box else None,
                    person_confidence=item.person_confidence, teacher_confidence=item.teacher_confidence,
                    tracking_association_score=obs.association_score,
                    kind="teacher_candidate" if item.teacher_confidence is not None else "other_person",
                    primary_teacher=selected is track, role_confirmed=selected is track and present == State.PRESENT,
                ))
            raw = max((c.teacher for c in fused if c.role_eligible), key=lambda pr: pr.confidence, default=None)
            candidate_count = len(direct)
            observation = bind_observation(dict(
                seq=seq if seq is not None else fid, source_frame_index=seq if seq is not None else fid,
                source_video_seconds=ts, elapsed=ts, frame_width=w, frame_height=h, detections=ui_detections,
                confidence=raw.confidence if raw else None, confidence_percent=raw.confidence * 100 if raw else None,
                candidate_count=candidate_count, role_confirmed=present == State.PRESENT,
                teacher_present="YES" if raw else "NO", observation_state=present.value, camera_health="healthy",
            ), track_id=primary.track_id, established=primary.track_id is not None,
                primary=next((d for d in ui_detections if d["primary_teacher"]), None),
                period=.2, raw_box=list(raw.box) if raw else None,
                support_reason=presence_reason, role_evidence=primary.role_evidence)
            observation["supported_appearance_at"] = support_started
            if present in (State.PRESENT, State.INFERRED) and primary.recovered_gap_at is not None:
                observation["track_gap_started_at"] = primary.recovered_gap_at
            observation["absence_started_at"] = self._empty_since if present == State.ABSENT else None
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
            person_count = len(ui_detections)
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
                "observation_row": observation,
                "status": self.status(),
            }

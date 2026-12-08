"""Separately labeled multi-candidate exam-hall diagnostic runner (no lecture reports)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import threading
from types import SimpleNamespace
import uuid

from .detectors import Frame, LocalDetector, Prediction, SyntheticDetector
from .fusion import Fusion
from .infer import recorded_frames
from .monitor import Monitor
from .recordings import RecordingCatalog
from .registry import selected_teacher
from .session import Phase, _confidence_band
from .tracking import Detection, TrackManager, TrackingConfig

SYNTHETIC_EXAM_FIXTURE = "Generated multi-invigilator exam fixture"

DISCLAIMER = (
    "Exam-hall multi-candidate diagnostic only. Anonymous tracks do not identify "
    "individuals, verify invigilators, or produce lecture punctuality/attendance reports."
)


def _synthetic_exam_stream(duration: float = 20.0):
    """Deterministic multi-candidate exam diagnostic fixture (no video or model)."""
    width, height = 640, 480
    boxes_by_frame = {}
    for t in range(int(duration)):
        cands = []
        if t < 16:
            # Invigilator candidate A patrolling left aisle
            x_a = 140 + (t * 8)
            cands.append(
                Prediction(
                    t,
                    float(t),
                    (x_a - 32, 90, x_a + 32, 260),
                    "synthetic_exam",
                    "1",
                    "teacher",
                    0.92 if t % 3 else 0.78,
                    "synthetic",
                    "cand-a",
                )
            )
        if 4 <= t < 14:
            # Second invigilator candidate B in right aisle
            x_b = 470 - ((t - 4) * 6)
            cands.append(
                Prediction(
                    t,
                    float(t),
                    (x_b - 30, 120, x_b + 30, 290),
                    "synthetic_exam",
                    "1",
                    "teacher",
                    0.84 if t % 2 else 0.65,
                    "synthetic",
                    "cand-b",
                )
            )
        if cands:
            boxes_by_frame[t] = cands
    image = SimpleNamespace(shape=(height, width, 3))
    frames = (Frame(t, float(t), image, source_pts_seconds=float(t)) for t in range(int(duration)))
    detector = SyntheticDetector(boxes_by_frame)
    fusion = Fusion(detector, person=None, cadence=1, nms=0.70, role_confirmation_confidence=0.449,
                    measurement_mode="synthetic", sampling_period=1.0)
    return frames, fusion, (width, height), float(duration)


class ExamDiagnosticRunner:
    """Single-worker multi-candidate exam diagnostic manager."""

    def __init__(self, root: Path, *, busy_guard=None, root_provider=None) -> None:
        self._static_root = Path(root)
        self._root_provider = root_provider
        self.lock = threading.Lock()
        self.busy_guard = busy_guard
        self.active: dict | None = None
        self.cancel: threading.Event | None = None
        self.worker: threading.Thread | None = None

    @property
    def root(self) -> Path:
        return Path(self._root_provider()) if self._root_provider else self._static_root

    @property
    def runtime(self) -> Path:
        return self.root / "private-data" / "runtime" / "exam_diagnostics"

    def _write_snapshot(self, snapshot: dict, *, persist_run: bool = False) -> None:
        self.runtime.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=self.runtime, delete=False) as tmp:
            json.dump(snapshot, tmp, allow_nan=False)
        Path(tmp.name).replace(self.runtime / "latest.json")
        if persist_run:
            run_file = self.runtime / f"{snapshot['diagnostic_id']}.json"
            with NamedTemporaryFile(mode="w", dir=self.runtime, delete=False) as tmp:
                json.dump(snapshot, tmp, allow_nan=False)
            Path(tmp.name).replace(run_file)

    def start(
        self,
        source: str,
        *,
        device: str | None = None,
        sample_fps: float = 2.0,
        max_seconds: float | None = None,
    ) -> str:
        if not math.isfinite(sample_fps) or not 0.2 <= sample_fps <= 10.0:
            raise ValueError("Sample FPS must be between 0.2 and 10.0.")
        if max_seconds is not None and (not math.isfinite(max_seconds) or max_seconds <= 0):
            raise ValueError("max_seconds must be positive when supplied.")
        if source != SYNTHETIC_EXAM_FIXTURE and not re.fullmatch(r"[0-9a-f]{32}", source):
            raise ValueError("Select an authorized exam recording ID or the synthetic exam fixture.")

        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("Exam diagnostic worker is busy.")
            if self.busy_guard and self.busy_guard():
                raise RuntimeError("A monitoring session is currently active; wait or stop it first.")

            diag_id = str(uuid.uuid4())
            cancel_ev = threading.Event()
            period = 1.0 / sample_fps

            if source == SYNTHETIC_EXAM_FIXTURE:
                frames, fusion, dims, total_duration = _synthetic_exam_stream(min(max_seconds or 20.0, 20.0))
                source_mode = "synthetic_exam_fixture"
                model_name = "Synthetic multi-candidate fixture"
                model_sha = None
                req_device = "synthetic"
                check_access = None
            else:
                catalog = RecordingCatalog(self.root)
                with catalog.exam_diagnostic(source) as pinned:
                    total_duration = pinned.duration if max_seconds is None else min(pinned.duration, float(max_seconds))
                    dims = None
                    check_access = pinned.check_access
                spec = selected_teacher(self.root)
                profile, _, _, _, _, preferred_device = Monitor.recorded_baseline(self.root)
                req_device = device or preferred_device
                if req_device not in {"cpu", "mps"}:
                    raise ValueError("Choose MPS or CPU explicitly for local exam diagnostic inference.")
                detector = LocalDetector(
                    spec,
                    profile.role_confirmation_confidence,
                    req_device,
                    candidate_threshold=profile.candidate_confidence,
                    resolution=profile.image_size,
                    nms_iou=profile.nms_iou,
                )
                fusion = Fusion(
                    detector,
                    person=None,
                    cadence=1,
                    nms=profile.nms_iou,
                    resolution=profile.image_size,
                    role_confirmation_confidence=profile.role_confirmation_confidence,
                    measurement_mode="recorded_neural",
                    configuration={"sample_fps": sample_fps, "imgsz": profile.image_size, "conf": profile.role_confirmation_confidence},
                    sampling_period=period,
                    model_checksum=spec.sha256,
                )
                source_mode = "recorded_exam_diagnostic"
                model_name = spec.version
                model_sha = spec.sha256
                frames = self._open_recording_frames(catalog, source, cancel_ev, period, total_duration)

            snapshot = {
                "diagnostic_id": diag_id,
                "workflow": "exam_hall_diagnostic",
                "lifecycle": Phase.READY.value,
                "source_id": source,
                "source_mode": source_mode,
                "model_version": model_name,
                "model_sha256": model_sha,
                "requested_device": req_device,
                "actual_device": None,
                "sample_fps": sample_fps,
                "duration": total_duration,
                "elapsed": 0.0,
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "disclaimer": DISCLAIMER,
                "lecture_reports_generated": False,
                "frame": {
                    "source_seconds": 0.0,
                    "frame_index": None,
                    "frame_width": dims[0] if dims else None,
                    "frame_height": dims[1] if dims else None,
                    "camera_health": "no_data",
                    "candidate_count": 0,
                    "highest_confidence": None,
                    "confidence_percent": None,
                    "confidence_color": "N/A",
                    "candidates": [],
                },
                "summary": {
                    "sampled_frames": 0,
                    "max_candidates": 0,
                    "mean_candidates": 0.0,
                    "zero_candidate_frames": 0,
                    "multi_candidate_frames": 0,
                    "unique_anonymous_tracks": 0,
                    "confidence_bands": {"green": 0, "yellow": 0, "red": 0},
                },
                "performance": {},
                "timeline": [],
                "error": None,
            }
            self.active = snapshot
            self.cancel = cancel_ev
            self._write_snapshot(snapshot)
            self.worker = threading.Thread(
                target=self._run_worker,
                args=(snapshot, frames, fusion, cancel_ev, total_duration),
                daemon=True,
            )
            self.worker.start()
            return diag_id

    @staticmethod
    def _open_recording_frames(catalog: RecordingCatalog, ident: str, cancel_ev: threading.Event, period: float, max_duration: float):
        import cv2
        with catalog.exam_diagnostic(ident) as source:
            cap = cv2.VideoCapture(source.decoder_path, cv2.CAP_FFMPEG)
            try:
                fps = cap.get(cv2.CAP_PROP_FPS)
                if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
                    raise ValueError("Cannot decode exam recording or determine its frame rate.")
                stride = max(1, round(fps * period))
                stub = SimpleNamespace(cancel=cancel_ev, source_end=None, policy=SimpleNamespace(duration=max_duration))
                yield from recorded_frames(cap, cv2, fps, stride, stub, 0.0, source.check_access)
            finally:
                cap.release()

    def _run_worker(self, snapshot: dict, frames, fusion: Fusion, cancel_ev: threading.Event, max_duration: float) -> None:
        tracker = TrackManager(
            config=TrackingConfig(
                association_iou=0.35,
                high_confidence_threshold=0.449,
                low_confidence_threshold=0.10,
                new_track_threshold=0.10,
                confirmation_observations=1,
                lost_track_retention_seconds=8.0,
                interruption_gap_seconds=2.5,
            )
        )
        counts: list[int] = []
        unique_tracks: set[str] = set()
        bands: Counter[str] = Counter()
        timeline: list[dict] = []

        snapshot["lifecycle"] = Phase.RUNNING.value
        self._write_snapshot(snapshot)
        try:
            for pkt in frames:
                if cancel_ev.is_set():
                    break
                if pkt.timestamp >= max_duration:
                    break
                fused = fusion.predict(pkt)
                eligible = [row for row in fused if row.role_eligible]
                dets = [
                    Detection(
                        pkt.timestamp,
                        row.teacher.box,
                        row.teacher.confidence,
                        row.teacher.track_id,
                        ambiguous=row.ambiguous,
                        role_eligible=True,
                    )
                    for row in eligible
                ]
                tracked = tracker.update(dets, timestamp=pkt.timestamp)
                cands = []
                for tr in tracked:
                    obs = tr.observations[-1]
                    if obs.timestamp == pkt.timestamp:
                        unique_tracks.add(tr.track_id)
                        band = _confidence_band(obs.confidence)
                        bands[band] += 1
                        cands.append(
                            {
                                "track_id": tr.track_id,
                                "confidence": round(obs.confidence, 6),
                                "confidence_percent": round(obs.confidence * 100.0, 1),
                                "confidence_color": band,
                                "box_xyxy": [round(float(v), 2) for v in obs.box],
                            }
                        )
                cands.sort(key=lambda c: c["confidence"], reverse=True)
                counts.append(len(cands))
                highest = cands[0]["confidence"] if cands else None
                h, w = getattr(pkt.image, "shape", (None, None))[:2]
                timeline.append(
                    {
                        "t": round(pkt.timestamp, 3),
                        "source_pts_seconds": pkt.source_pts_seconds,
                        "frame_index": pkt.identifier,
                        "candidate_count": len(cands),
                        "highest_confidence": highest,
                        "track_ids": [c["track_id"] for c in cands],
                        "candidates": cands,
                    }
                )
                perf = fusion.metrics_snapshot()
                snapshot.update(
                    {
                        "elapsed": round(pkt.timestamp, 3),
                        "actual_device": perf.get("actual_device"),
                        "performance": perf,
                        "frame": {
                            "source_seconds": round(pkt.timestamp, 3),
                            "frame_index": pkt.identifier,
                            "frame_width": int(w) if w else None,
                            "frame_height": int(h) if h else None,
                            "camera_health": "healthy",
                            "candidate_count": len(cands),
                            "highest_confidence": highest,
                            "confidence_percent": round(highest * 100.0, 1) if highest is not None else None,
                            "confidence_color": _confidence_band(highest),
                            "candidates": cands,
                        },
                        "summary": {
                            "sampled_frames": len(counts),
                            "max_candidates": max(counts, default=0),
                            "mean_candidates": round(sum(counts) / len(counts), 3) if counts else 0.0,
                            "zero_candidate_frames": sum(1 for c in counts if c == 0),
                            "multi_candidate_frames": sum(1 for c in counts if c >= 2),
                            "unique_anonymous_tracks": len(unique_tracks),
                            "confidence_bands": {
                                "green": bands.get("green", 0),
                                "yellow": bands.get("yellow", 0),
                                "red": bands.get("red", 0),
                            },
                        },
                        "timeline": timeline[-200:],
                    }
                )
                self._write_snapshot(snapshot)

            snapshot["lifecycle"] = Phase.CANCELLED.value if cancel_ev.is_set() else Phase.COMPLETED.value
            if snapshot["lifecycle"] == Phase.CANCELLED.value:
                snapshot["frame"] = {
                    "source_seconds": snapshot["elapsed"],
                    "frame_index": None,
                    "frame_width": snapshot["frame"].get("frame_width"),
                    "frame_height": snapshot["frame"].get("frame_height"),
                    "camera_health": "no_data",
                    "candidate_count": 0,
                    "highest_confidence": None,
                    "confidence_percent": None,
                    "confidence_color": "N/A",
                    "candidates": [],
                }
            snapshot["full_timeline"] = timeline
            self._write_snapshot(snapshot, persist_run=True)
        except Exception as exc:
            snapshot["lifecycle"] = Phase.FAILED.value
            snapshot["error"] = str(exc)
            snapshot["frame"] = {
                "source_seconds": snapshot.get("elapsed", 0.0),
                "frame_index": None,
                "frame_width": snapshot["frame"].get("frame_width"),
                "frame_height": snapshot["frame"].get("frame_height"),
                "camera_health": "no_data",
                "candidate_count": 0,
                "highest_confidence": None,
                "confidence_percent": None,
                "confidence_color": "N/A",
                "candidates": [],
            }
            self._write_snapshot(snapshot, persist_run=True)
        finally:
            close = getattr(frames, "close", None)
            if close:
                close()
            fusion.close()

    def stop(self, diagnostic_id: str) -> dict:
        with self.lock:
            if not self.active or self.active["diagnostic_id"] != diagnostic_id:
                raise KeyError(diagnostic_id)
            if self.cancel:
                self.cancel.set()
            return self.status()

    def status(self) -> dict:
        if self.active:
            out = dict(self.active)
            out.pop("full_timeline", None)
            return out
        path = self.runtime / "latest.json"
        if not path.exists():
            return {"lifecycle": Phase.CREATED.value, "workflow": "exam_hall_diagnostic", "disclaimer": DISCLAIMER}
        last = json.loads(path.read_text())
        if last.get("lifecycle") in (Phase.READY.value, Phase.RUNNING.value):
            last.update(lifecycle=Phase.FAILED.value, error="Exam diagnostic worker interrupted. Start a new run.")
        last.pop("full_timeline", None)
        return last

    def get_run(self, diagnostic_id: str) -> dict | None:
        if not re.fullmatch(r"[0-9a-f-]{36}", diagnostic_id):
            return None
        path = self.runtime / f"{diagnostic_id}.json"
        if path.exists():
            return json.loads(path.read_text())
        if self.active and self.active.get("diagnostic_id") == diagnostic_id:
            return dict(self.active)
        return None

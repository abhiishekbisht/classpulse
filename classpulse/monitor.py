"""Local video-analysis worker backed by the selected Hybrid G profile."""
import json
import math
import os
from dataclasses import asdict, replace
from datetime import datetime
import re
import threading
from pathlib import Path

from .calibration import CameraCalibration
from .pipeline_errors import log_failure, persist
from .core.config import DEFAULT_RECORDED_PROFILE, load_classpulse_config
from .detectors import LocalDetector, ModelSpec
from .fusion import Fusion
from .session import Session, StudioSessionPersistence
from .inference_config import load_profiles
from .intelligence import RoleIntelligenceConfig
from .tracking import TrackingConfig
from .recordings import RecordingCatalog
from .repositories import StudioRepository
from .registry import selected_teacher
from .detection_store import DetectionStore


class Monitor:
    def __init__(self, root: Path):
        self.root = root
        self.runtime = root/'private-data'/'runtime'/'monitor'
        self.lock = threading.Lock()
        self.active = None
        self.worker = None
        self.channels = {}

    @staticmethod
    def recorded_baseline(root: Path, profile_id: str | None = None):
        """Load the configured production or opt-in hybrid profile."""
        inference_path = root/'configs'/'inference_profiles.json'
        profile_data = json.loads(inference_path.read_text())
        baseline_id, profiles = load_profiles(inference_path)
        if profile_id in {"hybrid_e", "hybrid_g", "hybrid_g2"}:
            base_prof = profiles.get("fps_5") or profiles[baseline_id]
            inference = replace(base_prof, identifier=profile_id, role_confirmation_confidence=0.35, sampling_fps=5)
            chosen_id = profile_id
        elif profile_id == "hybrid_g3":
            base_prof = profiles.get("fps_5") or profiles[baseline_id]
            inference = replace(base_prof, identifier="hybrid_g3", nms_iou=0.50, role_confirmation_confidence=0.449, sampling_fps=5)
            chosen_id = "hybrid_g3"
        else:
            chosen_id = profile_id if (profile_id and profile_id in profiles) else baseline_id
            inference = profiles[chosen_id]
        preferred_device = profile_data.get('defaults',{}).get('preferred_device','cpu')
        tracking_data = json.loads((root/'configs'/'tracking_profiles.json').read_text())
        tracking_id = tracking_data['defaults']['baseline']
        tracking = TrackingConfig(**tracking_data['profiles'][tracking_id])
        if chosen_id == "hybrid_g3":
            tracking = replace(tracking, allow_track_recovery=True)
        role_data = json.loads((root/'configs'/'role_intelligence_profiles.json').read_text())
        role_id = chosen_id if chosen_id in role_data['profiles'] else role_data['defaults']['baseline']
        role = RoleIntelligenceConfig(**role_data['profiles'][role_id])
        if chosen_id == "hybrid_g3" and os.getenv("CLASSPULSE_CCTV_OCCLUSION_3S") == "1":
            role = replace(role, track_presence_short_gap_seconds=3.0)
        return inference, tracking_id, tracking, role_id, role, preferred_device

    @staticmethod
    def resolve_sampling_fps(fps_preset: str | None) -> tuple[str, int]:
        preset = str(fps_preset or "adaptive").lower()
        mapping = {"5": 5, "10": 10, "15": 15, "30": 30, "adaptive": 10}
        return (preset if preset in mapping else "adaptive"), mapping.get(preset, 10)

    def start(self, source, model="", approved=False, duration=None, room="Standalone video", assignment=None, device=None, profile_id=None, mode="live", fps_preset="adaptive", lecture_occurrence_id=None, recording_offset_seconds=None):
        if not re.fullmatch("[0-9a-f]{32}", source):
            raise ValueError("Select an uploaded recording from the Studio library.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("Another video analysis is already running; wait for it to finish.")
            known_failure = StudioRepository().repeated_decode_failure(source)
            if known_failure:
                raise ValueError(known_failure)
            session, frames = self.prepare_recorded_session(
                source, room=room, device=device, profile_id=profile_id, mode=mode,
                fps_preset=fps_preset, lecture_occurrence_id=lecture_occurrence_id,
                recording_offset_seconds=recording_offset_seconds,
            )
            self.register_recorded_session(session, recording_offset_seconds=recording_offset_seconds)
            self.channels = {session.id: session.preview_channel}
            self.active = session
            self.worker = threading.Thread(target=self.execute, args=(session, frames), daemon=True)
            self.worker.start()
            return session.id

    def prepare_recorded_session(
        self, source, *, room="Standalone video", device=None, profile_id=None, mode="live",
        fps_preset="adaptive", lecture_occurrence_id=None, recording_offset_seconds=None,
        source_metadata=None, preview=True,
    ):
        """Build the Studio recording pipeline before opening its analysis ledger."""
        catalog = RecordingCatalog(self.root)
        with catalog.analysis(source) as pinned:
            duration, native_fps = pinned.duration, pinned.frame_rate
        spec = selected_teacher(self.root)
        profile, tracking_id, tracking, role_id, role, preferred_device = self.recorded_baseline(
            self.root, profile_id=profile_id or DEFAULT_RECORDED_PROFILE,
        )
        preset_name, target_fps = self.resolve_sampling_fps(fps_preset)
        profile = replace(profile, sampling_fps=target_fps)
        requested_device = device or preferred_device
        if requested_device not in {"cpu", "mps", "cuda"}:
            raise ValueError("Choose CPU, MPS or CUDA for local inference")
        actual_device = requested_device
        if requested_device != "cpu":
            import torch
            available = (torch.cuda.is_available() if requested_device == "cuda"
                         else torch.backends.mps.is_available())
            if not available:
                actual_device = "cpu"
        lecture_context = None
        classroom_id = None
        geometry = None
        if lecture_occurrence_id:
            from .classroom_timetable import TimetableRepository
            found = TimetableRepository().get_occurrence_with_classroom(lecture_occurrence_id)
            if not found:
                raise ValueError("Selected lecture occurrence was not found.")
            occ, cls_row = found
            if occ.get("status") == "cancelled":
                raise ValueError("The selected lecture is cancelled")
            classroom_id = occ["classroom_id"]
            room = cls_row.get("room_code") or room
            if cls_row.get("calibration"):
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
                "recording_offset_seconds": float(recording_offset_seconds or 0.0),
            }
        if geometry is None:
            path = self.root / "configs/calibration.json"
            geometry = CameraCalibration.from_dict(json.loads(path.read_text())) if path.exists() else None
        person_data = json.loads((self.root / "configs/person_detector.json").read_text())
        person_spec = ModelSpec.from_config(person_data, self.root)
        person_detector = LocalDetector(person_spec, .25, actual_device, candidate_threshold=.25, resolution=profile.image_size, nms_iou=.7)
        if native_fps is None or not math.isfinite(native_fps) or native_fps <= 0:
            raise ValueError("Cannot determine the validated recording frame rate")
        stride = max(1, round(native_fps / target_fps))
        period = stride / native_fps
        backend_config = {
            "track_high_thresh": .35,
            "track_low_thresh": .10,
            "new_track_thresh": .25,
            "track_buffer_seconds": 2.5 if tracking.allow_track_recovery else None,
            "frame_rate": 1 / period,
        }
        config = {"profile": profile.identifier, "image_size": profile.image_size,
                  "candidate_confidence": profile.candidate_confidence,
                  "role_confirmation_confidence": profile.role_confirmation_confidence,
                  "nms_iou": profile.nms_iou, "sampling_fps": profile.sampling_fps,
                  "fps_preset": preset_name,
                  "preferred_device": requested_device, "tracking_profile": tracking_id,
                  "role_profile": role_id, "requested_device": requested_device,
                  "requested_devices": {"teacher": requested_device, "person": requested_device},
                  "requested_sampling_fps": target_fps, "native_source_fps": native_fps,
                  "effective_observation_fps": 1 / period, "effective_observation_period": period,
                  "sampling_stride": stride, "preserve_teacher_candidates": True, "person_cadence": 1,
                  "temporal_engine_version": "v2_track_aware_debounced",
                  "track_recovery_enabled": bool(tracking.allow_track_recovery),
                  "person_detector": {
                      "identifier": person_spec.identifier, "version": person_spec.version,
                      "sha256": person_spec.sha256, "backend": person_spec.backend,
                      "class_id": person_spec.class_id, "task": person_spec.task,
                      "candidate_confidence": .25, "image_size": profile.image_size, "nms_iou": .7,
                  },
                  "tracking_association_iou": profile.tracking_association_iou,
                  "tracking": asdict(tracking), "backend_tracking": backend_config,
                  "role": asdict(role), "calibration": geometry.to_dict() if geometry else None,
                  "temporal_policy": load_classpulse_config()}
        session = Session(self.runtime, duration, period, Fusion(
            LocalDetector(spec, profile.role_confirmation_confidence, actual_device,
                          candidate_threshold=profile.candidate_confidence,
                          resolution=profile.image_size, nms_iou=profile.nms_iou),
            person=person_detector, cadence=1, nms=profile.nms_iou, preserve_teacher_candidates=True,
            role_confirmation_confidence=profile.role_confirmation_confidence,
            sampling_period=period, model_checksum=spec.sha256,
            measurement_mode="recorded_neural", configuration=config),
            room=room or "Standalone video", model=spec.identifier,
            version=spec.version, checksum=spec.sha256, geometry=geometry,
            threshold=profile.candidate_confidence,
            role_confirmation_threshold=profile.role_confirmation_confidence,
            tracking_association_iou=profile.tracking_association_iou,
            tracking_config=tracking, role_intelligence_config=role,
            role_profile_id=role_id, evidence_allowed=False,
            persistence=StudioSessionPersistence(), detection_store=DetectionStore(),
            defer_completion=True)
        from .progressive import PreviewChannel
        channel = PreviewChannel(session.id, mode) if preview else None
        if channel:
            session.on_frame = channel.publish
        if lecture_context:
            from time import monotonic
            from .punctuality import LecturePunctualityEngine

            p_engine = LecturePunctualityEngine()
            if channel:
                scheduled_seconds = (datetime.fromisoformat(lecture_context["scheduled_end_at"])
                                     - datetime.fromisoformat(lecture_context["scheduled_start_at"])).total_seconds()
                channel.set_evidence_window(scheduled_seconds, lecture_context["recording_offset_seconds"],
                                            p_engine.report_policy)
            last_push = -1.0
            last_event = None

            def sync(snapshot, *, final=False):
                nonlocal last_push, last_event
                ledger = snapshot["presence_ledger"]
                event = (ledger["arrival_at"], ledger["departures"])
                now = monotonic()
                if final or event != last_event or now - last_push >= 1.0:
                    persist(lambda: p_engine.sync_presence(
                        lecture_context["occurrence_id"], session.id, ledger, snapshot["elapsed"],
                        offset=lecture_context["recording_offset_seconds"], final=final,
                    ), session_id=session.id, stage="scheduled_punctuality")
                    last_push, last_event = now, event

            def on_publish(snapshot):
                if snapshot["lifecycle"] == "RUNNING":
                    sync(snapshot)

            session.on_publish = on_publish
            session.sync_punctuality = sync
        session.preview_channel = channel
        session.root = self.root
        from .tracking import UltralyticsByteTrackAdapter
        session.backend_tracker = UltralyticsByteTrackAdapter(**backend_config)
        session.metadata.update(tracker="Ultralytics ByteTrack + anonymous temporal tracker", person_model=person_spec.identifier, analysis_mode=mode, source_id=source, source_mode="recorded_neural",
                                monitoring_mode="recorded_neural", standalone=not bool(lecture_context),
                                lecture_context=lecture_context, source_fps=native_fps,
                                target_sampling_fps=1 / period, edited_recording=True)
        if source_metadata is not None:
            session.metadata["source_metadata"] = source_metadata
        frames = self.recording(catalog, source, session, 0., native_fps, stride)

        return session, frames

    @staticmethod
    def register_recorded_session(session, *, recording_offset_seconds=None):
        metadata = session.metadata
        lecture = metadata["lecture_context"] or {}
        persist(lambda: StudioRepository().create_analysis(
            session.id, metadata["source_id"],
            model_profile=session.fusion.performance.configuration["profile"],
            classroom_id=lecture.get("classroom_id"),
            lecture_occurrence_id=lecture.get("occurrence_id"),
            recording_offset_seconds=recording_offset_seconds,
        ), session_id=session.id, stage="session_registration")

    @staticmethod
    def recording(catalog, ident, session, offset, native_fps, stride):
        import cv2
        from .infer import recorded_frames

        with catalog.analysis(ident) as source:
            cap = cv2.VideoCapture(source.decoder_path, cv2.CAP_FFMPEG)
            try:
                fps = cap.get(cv2.CAP_PROP_FPS)
                if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
                    raise ValueError("Cannot decode recording or determine its frame rate")
                if not math.isclose(fps, native_fps, rel_tol=1e-6):
                    raise ValueError("Decoded frame rate differs from validated source timing")
                import time
                started = time.perf_counter()
                processed = 0
                for packet in recorded_frames(cap, cv2, fps, stride, session, offset, source.check_access):
                    processed += 1
                    if processed % 10 == 0:
                        elapsed = max(0.001, time.perf_counter() - started)
                        session.metadata["actual_processing_fps"] = round(processed / elapsed, 2)
                    yield packet
                if not session.cancel.is_set():
                    decoded = session.source_end or 0.0
                    expected = session.policy.duration
                    if expected - decoded > max(.1, 2.0 / fps):
                        from .pipeline_errors import PipelineFailure
                        session.metadata.update(decoded_source_end_seconds=decoded, analysis_complete=False)
                        raise PipelineFailure("recording_decode",
                            f"Decoding stopped at {decoded:.2f}s of {expected:.2f}s. Validate a repaired copy and start a new analysis.")
            finally:
                cap.release()

    @staticmethod
    def execute(session, frames, *, validate_report=None):
        try:
            session.run(frames)
            if session.phase.value not in ("FINALIZING", "COMPLETED"):
                return
            if session.preview_channel:
                session.preview_channel.flush()
            from .report_completion import complete_analysis_report

            sync = session.sync_punctuality
            finished = complete_analysis_report(
                session.root, session.id, session.preview_channel,
                finish_source=(lambda: sync(session.snapshot, final=True)) if sync else None,
                before_ready=validate_report,
            )
            session.adopt_completion(finished)
        except Exception as exc:
            if session.phase.value != "FAILED":
                session.mark_failed(exc, default_stage="inference")
        finally:
            if session.preview_channel:
                session.preview_channel.finish(session.phase.value)
            close = getattr(session.fusion, "close", None)
            if close:
                try:
                    close()
                except Exception as exc:
                    log_failure(session.id, "detector_cleanup", exc)
            import gc
            gc.collect()
            try:
                import torch
                if hasattr(torch, "mps") and torch.backends.mps.is_available():
                    torch.mps.empty_cache()
            except (ImportError, RuntimeError) as exc:
                log_failure(session.id, "device_cleanup", exc)

    def stop(self, identifier):
        with self.lock:
            if not self.active or self.active.id != identifier:
                raise KeyError(identifier)
            self.active.cancel.set()
            return self.status()

    def status(self):
        if self.active:
            return self.active.snapshot or dict(session_id=self.active.id,lifecycle=self.active.phase.value)
        return dict(lifecycle="CREATED")

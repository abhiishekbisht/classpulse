"""Local video-analysis worker backed by the selected Hybrid G profile."""
import json
import re
import threading
from pathlib import Path

from .calibration import CameraCalibration
from .detectors import LocalDetector, ModelSpec
from .fusion import Fusion
from .session import Session, StudioSessionPersistence
from .inference_config import load_profiles
from .intelligence import RoleIntelligenceConfig
from .tracking import TrackingConfig
from .recordings import RecordingCatalog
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
        from dataclasses import replace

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
            catalog = RecordingCatalog(self.root)
            with catalog.analysis(source) as pinned:
                duration = pinned.duration
            spec = selected_teacher(self.root)
            profile, tracking_id, tracking, role_id, role, preferred_device = self.recorded_baseline(self.root, profile_id=profile_id or "hybrid_g3")
            preset_name, target_fps = self.resolve_sampling_fps(fps_preset)
            from dataclasses import replace
            profile = replace(profile, sampling_fps=target_fps)
            requested_device = device or preferred_device
            if requested_device not in {"cpu", "mps"}:
                raise ValueError("Choose MPS or CPU explicitly for local inference")
            lecture_context = None
            classroom_id = None
            geometry = None
            if lecture_occurrence_id:
                from .classroom_timetable import TimetableRepository
                found = TimetableRepository().get_occurrence_with_classroom(lecture_occurrence_id)
                if not found:
                    raise ValueError("Selected lecture occurrence was not found.")
                occ, cls_row = found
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
            person_detector = LocalDetector(person_spec, .25, requested_device, candidate_threshold=.25, resolution=profile.image_size, nms_iou=.7)
            period = 1 / profile.sampling_fps
            config = {"profile": profile.identifier, "image_size": profile.image_size,
                      "candidate_confidence": profile.candidate_confidence,
                      "role_confirmation_confidence": profile.role_confirmation_confidence,
                      "nms_iou": profile.nms_iou, "sampling_fps": profile.sampling_fps,
                      "fps_preset": preset_name,
                      "preferred_device": requested_device, "tracking_profile": tracking_id,
                      "role_profile": role_id}
            session = Session(self.runtime, duration, period, Fusion(
                LocalDetector(spec, profile.role_confirmation_confidence, requested_device,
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
            channel = PreviewChannel(session.id, mode)
            if lecture_context:
                from datetime import datetime, timedelta
                from .punctuality import LecturePunctualityEngine
                p_engine = LecturePunctualityEngine()
                sched_start = datetime.fromisoformat(lecture_context["scheduled_start_at"])
                occ_id = lecture_context["occurrence_id"]
                def _on_frame(packet, observation, duration):
                    channel.publish(packet, observation, duration)
                    try:
                        obs_ts = sched_start + timedelta(seconds=float(observation.get("source_video_seconds") or 0.0))
                        p_engine.record_observation(
                            occ_id,
                            observed_at=obs_ts,
                            camera_health=observation.get("camera_health") or "healthy",
                            observation_state=observation.get("observation_state") or "none",
                            role_confirmed=bool(observation.get("role_confirmed")),
                            candidate_count=int(observation.get("candidate_count") or 0),
                            detections=observation.get("detections") or [],
                            frame_width=observation.get("frame_width"),
                            frame_height=observation.get("frame_height"),
                            session_id=session.id,
                        )
                    except Exception:
                        pass
                session.on_frame = _on_frame
            else:
                session.on_frame = channel.publish
            session.preview_channel = channel
            session.root = self.root
            self.channels = {session.id: channel}
            from .tracking import UltralyticsByteTrackAdapter
            session.backend_tracker = UltralyticsByteTrackAdapter(
                track_high_thresh=.35,
                track_low_thresh=.10,
                new_track_thresh=.25,
                track_buffer_seconds=2.5 if tracking.allow_track_recovery else None,
                frame_rate=float(target_fps),
            )
            session.metadata.update(tracker="Ultralytics ByteTrack + anonymous temporal tracker", person_model=person_spec.identifier, analysis_mode=mode, source_id=source, source_mode="recorded_neural",
                                    monitoring_mode="recorded_neural", standalone=not bool(lecture_context),
                                    lecture_context=lecture_context)
            offset_sec = float(recording_offset_seconds or 0.0)
            frames = self.recording(catalog, source, session, offset_sec)
            from .repositories import StudioRepository
            StudioRepository().create_analysis(
                session.id,
                source,
                model_profile=profile.identifier,
                classroom_id=classroom_id,
                lecture_occurrence_id=lecture_occurrence_id,
                recording_offset_seconds=recording_offset_seconds,
            )
            self.active = session
            self.worker = threading.Thread(target=self.execute, args=(session, frames), daemon=True)
            self.worker.start()
            return session.id

    @staticmethod
    def recording(catalog, ident, session, offset):
        import cv2
        import math
        from .infer import recorded_frames

        with catalog.analysis(ident) as source:
            cap = cv2.VideoCapture(source.decoder_path, cv2.CAP_FFMPEG)
            try:
                fps = cap.get(cv2.CAP_PROP_FPS)
                if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
                    raise ValueError("Cannot decode recording or determine its frame rate")
                stride = max(1, round(fps * session.period))
                session.period = stride / fps
                session.metadata["source_fps"] = round(float(fps), 2)
                session.metadata["target_sampling_fps"] = round(float(fps / stride), 2)
                # Process recorded frames ahead of native <video> playback without artificial real-time sleeps.
                # Adaptive preset monitors measured processing throughput and adjusts effective reporting.
                import time
                started = time.perf_counter()
                processed = 0
                for packet in recorded_frames(cap, cv2, fps, stride, session, offset, source.check_access):
                    processed += 1
                    if processed % 10 == 0:
                        elapsed = max(0.001, time.perf_counter() - started)
                        session.metadata["actual_processing_fps"] = round(processed / elapsed, 2)
                    yield packet
            finally:
                cap.release()

    @staticmethod
    def execute(session,frames):
        try:
            session.run(frames)
            if session.phase.value in ("FINALIZING", "COMPLETED"):
                session.preview_channel.flush()
                from .analysis_report import generate_report
                mp4_ready = None
                mp4_status = None
                try:
                    generate_report(session.root, session.id, session.preview_channel)
                    if session.metadata.get("analysis_mode") == "fast":
                        from .server import export_annotated_mp4
                        export_annotated_mp4(session.id)
                        mp4_ready = True
                        mp4_status = "ready"
                    session.finalize_completion(
                        report_ready=True,
                        report_status="ready",
                        annotated_mp4_ready=mp4_ready,
                        annotated_mp4_status=mp4_status,
                    )
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).exception("Report generation failed for session %s", session.id)
                    session.finalize_completion(
                        report_ready=False,
                        report_status="failed",
                        report_error=str(exc),
                    )
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception("Monitoring session %s failed",session.id)
            if hasattr(session, "finalize_completion"):
                session.finalize_completion(report_ready=False, report_status="failed", report_error=str(exc))
        finally:
            session.preview_channel.finish(session.phase.value)
            close=getattr(session.fusion,"close",None)
            if close:
                close()
            import gc
            gc.collect()
            try:
                import torch
                if hasattr(torch, "mps") and torch.backends.mps.is_available():
                    torch.mps.empty_cache()
            except Exception:
                pass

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

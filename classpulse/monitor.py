"""One local monitoring worker, using the same Session as the recording CLI."""
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace

from .calibration import CameraCalibration
from .detectors import Frame, Prediction, SyntheticDetector, LocalDetector
from .fusion import Fusion
from .session import Session, Phase
from .inference_config import load_profiles
from .intelligence import RoleIntelligenceConfig
from .tracking import TrackingConfig
from .occurrences import get_occurrence, recording_window, scheduled_duration
from .recordings import RecordingCatalog
from .registry import selected_teacher

DEMO = "55-minute doorway and camera interruption"


SCENARIOS = [DEMO,"On time","Late arrival","Absent first fifteen minutes","Occlusion","Exactly 75 percent","Camera failure"]


def extended_fixture(name, duration=3300):
    from .detectors import Prediction
    arrival = {"On time":0,"Late arrival":400,"Absent first fifteen minutes":920,
               "Occlusion":0,"Exactly 75 percent":823,"Camera failure":0}[name]
    zone = [[0,0],[.49,0],[.49,1],[0,1]]
    geometry = CameraCalibration.from_dict(dict(teaching_zone=zone,seating_zone=zone,
                                      entrance_exit_line=dict(start=[.5,.2],end=[.5,.8])))
    class Script:
        def predict(self, frame):
            i = frame.identifier
            if i<arrival or name=="Occlusion" and 120<=i<124:
                return []
            x = 56 if i==arrival else 44
            return [Prediction(i,frame.timestamp,(x-20,10,x+20,50),"fixture","1","teacher",.92,"script")]
    def frames():
        for t in range(int(duration)):
            if name=="Camera failure" and 500<=t<2000:
                continue
            image = SimpleNamespace(shape=(100,100,3),reviewed_empty=t<arrival)
            yield Frame(t,t,image)
    return frames(),Fusion(Script()),geometry


def fixture():
    # Camera clock skips forward while the source is disconnected.
    times = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 3297, 3298, 3299]
    centers = [56,44,44,44,None,44,56,56,56,44,44,44,44,44,44]
    boxes = {}
    people = {}
    for i,(t,x) in enumerate(zip(times,centers)):
        if x is not None:
            box = (x-20,10,x+20,50)
            boxes[i] = [Prediction(i,t,box,"fixture","1","teacher",.92,"script")]
            people[i] = [Prediction(i,t,box,"person-fixture","1","person",.88,"script")]
    image = SimpleNamespace(shape=(100,100,3))
    frames = (Frame(i,t,image) for i,t in enumerate(times))
    zone = [[0,0],[.49,0],[.49,1],[0,1]]
    geometry = CameraCalibration.from_dict(dict(teaching_zone=zone,seating_zone=zone,
                         entrance_exit_line=dict(start=[.5,.2],end=[.5,.8])))
    return frames,Fusion(SyntheticDetector(boxes),SyntheticDetector(people),cadence=1),geometry


def scripted_session(runtime, source, room, on_publish=None, duration=3300):
    if source not in SCENARIOS:
        raise ValueError("Unknown scripted scenario")
    frames, fusion, geometry = fixture() if source == DEMO else extended_fixture(source, duration)
    session = Session(runtime, duration, 1, fusion, geometry=geometry, scripted=True,
                      preliminary=True, room=room, on_publish=on_publish)
    return session, frames


class Monitor:
    def __init__(self, root: Path):
        self.root = root
        self.runtime = root/'private-data'/'runtime'/'monitor'
        self.lock = threading.Lock()
        self.active = None
        self.worker = None

    def choices(self):
        def files(directory, pattern):
            return {p.name:p for p in directory.glob(pattern) if p.is_file() and not p.is_symlink()}
        return (files(self.root/'private-data'/'recordings','*.mp4'),
                files(self.root/'configs'/'models','*.json'))

    @staticmethod
    def recorded_baseline(root: Path, profile_id: str | None = None):
        """Load the configured production or opt-in hybrid profile."""
        from dataclasses import replace

        inference_path = root/'configs'/'inference_profiles.json'
        profile_data = json.loads(inference_path.read_text())
        baseline_id, profiles = load_profiles(inference_path)
        if profile_id in {"hybrid_e", "hybrid_g"}:
            base_prof = profiles.get("fps_5") or profiles[baseline_id]
            inference = replace(base_prof, identifier=profile_id, role_confirmation_confidence=0.35, sampling_fps=5)
            chosen_id = profile_id
        else:
            chosen_id = profile_id if (profile_id and profile_id in profiles) else baseline_id
            inference = profiles[chosen_id]
        preferred_device = profile_data.get('defaults',{}).get('preferred_device','cpu')
        tracking_data = json.loads((root/'configs'/'tracking_profiles.json').read_text())
        tracking_id = tracking_data['defaults']['baseline']
        tracking = TrackingConfig(**tracking_data['profiles'][tracking_id])
        role_data = json.loads((root/'configs'/'role_intelligence_profiles.json').read_text())
        role_id = chosen_id if chosen_id in role_data['profiles'] else role_data['defaults']['baseline']
        role = RoleIntelligenceConfig(**role_data['profiles'][role_id])
        return inference, tracking_id, tracking, role_id, role, preferred_device

    def start(self, source, model, approved, duration, room, assignment=None, device=None, profile_id=None):
        if source not in SCENARIOS and not re.fullmatch("[0-9a-f]{32}", source):
            raise ValueError("Select a catalog recording ID; the legacy approval flag is insufficient.")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("Worker capacity reached. This lecture is unmonitored until a worker is available.")
            if source in SCENARIOS:
                if assignment:
                    duration = scheduled_duration(assignment)
                    room = assignment["room"]
                session, frames = scripted_session(self.runtime, source, room, duration=duration)
            else:
                catalog = RecordingCatalog(self.root)
                with catalog.analysis(source) as pinned:
                    if not assignment:
                        raise ValueError("Select a dated occurrence for this recording.")
                    assignment = get_occurrence(self.root, assignment["lecture_id"])
                    duration, offset = recording_window(assignment, source)
                    if offset + pinned.duration <= 0:
                        raise ValueError("The clip ends before this occurrence begins.")
                    evidence_allowed = pinned.evidence_allowed
                    evidence_retention_days = pinned.evidence_retention_days
                    evidence_valid_until = pinned.evidence_valid_until
                room = assignment["room"]
                spec = selected_teacher(self.root)
                if model not in ("", spec.version, spec.version + ".json"):
                    raise ValueError("Choose the currently selected registered model.")
                profile, tracking_id, tracking, role_id, role, preferred_device = self.recorded_baseline(self.root, profile_id=profile_id)
                requested_device = device or preferred_device
                if requested_device not in {"cpu","mps"}:
                    raise ValueError("Choose MPS or CPU explicitly for local inference")
                path = self.root/'configs/calibration.json'
                geometry = CameraCalibration.from_dict(json.loads(path.read_text())) if path.exists() else None
                period = 1/profile.sampling_fps
                config = {"profile": profile.identifier, "image_size": profile.image_size,
                          "candidate_confidence": profile.candidate_confidence,
                          "role_confirmation_confidence": profile.role_confirmation_confidence,
                          "nms_iou": profile.nms_iou, "sampling_fps": profile.sampling_fps,
                          "preferred_device": requested_device, "tracking_profile": tracking_id,
                          "role_profile": role_id}
                session = Session(self.runtime,duration,period,Fusion(
                                  LocalDetector(spec,profile.role_confirmation_confidence,requested_device,
                                                candidate_threshold=profile.candidate_confidence,
                                                resolution=profile.image_size,nms_iou=profile.nms_iou),
                                  cadence=1,nms=profile.nms_iou,
                                  role_confirmation_confidence=profile.role_confirmation_confidence,
                                  sampling_period=period,model_checksum=spec.sha256,
                                  measurement_mode="recorded_neural",configuration=config),room=room,
                                  model=spec.identifier,version=spec.version,checksum=spec.sha256,
                                  geometry=geometry,threshold=profile.candidate_confidence,
                                  role_confirmation_threshold=profile.role_confirmation_confidence,
                                  tracking_association_iou=profile.tracking_association_iou,
                                  tracking_config=tracking,role_intelligence_config=role,
                                  role_profile_id=role_id,
                                  camera_id=assignment.get("camera_id") if assignment else None,
                                  evidence_allowed=evidence_allowed,
                                  evidence_retention_days=evidence_retention_days,
                                  evidence_valid_until=evidence_valid_until)
                frames = self.recording(catalog, source, session, offset)
            source_mode = "synthetic_demo" if source in SCENARIOS else "recorded_neural"
            session.metadata.update(source_id=source, source_mode=source_mode,
                                    monitoring_mode=source_mode)
            if assignment:
                session.metadata.update(
                    occurrence=dict(assignment),
                    lecture_id=assignment["lecture_id"],
                    classroom_id=assignment.get("classroom_id", assignment["room"]),
                    subject=assignment.get("subject", "Unspecified subject"),
                    teacher=assignment["teacher"],
                    date=assignment.get("date"),
                    timezone=assignment.get("timezone"),
                    period=assignment.get("period"),
                    scheduled_start=assignment["start"],
                    scheduled_end=assignment["end"],
                    schedule=f'{assignment["start"]}–{assignment["end"]}',
                    camera_id=assignment.get("camera_id"),
                    source_id=assignment.get("source") or source,
                    monitoring_mode=assignment["monitoring_mode"],
                    source_mode=source_mode,
                )
            from .ledger import Ledger
            session.ledger = Ledger(self.runtime.parent/"reports.sqlite3")
            self.active = session
            self.worker = threading.Thread(target=self.execute,args=(session,frames),daemon=True)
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
                yield from recorded_frames(cap, cv2, fps, stride, session, offset, source.check_access)
            finally:
                cap.release()

    @staticmethod
    def execute(session,frames):
        try:
            session.run(frames)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Monitoring session %s failed",session.id)
        finally:
            close=getattr(session.fusion,"close",None)
            if close:
                close()
            import gc
            gc.collect()

    def stop(self, identifier):
        with self.lock:
            if not self.active or self.active.id != identifier:
                raise KeyError(identifier)
            self.active.cancel.set()
            return self.status()

    def status(self):
        if self.active:
            return self.active.snapshot or dict(session_id=self.active.id,lifecycle=self.active.phase.value)
        path = self.runtime/'latest.json'
        if not path.exists():
            return dict(lifecycle="CREATED")
        last = json.loads(path.read_text())
        if last['lifecycle'] in ('READY','RUNNING'):
            last.update(lifecycle="FAILED",error="Worker interrupted. Start a new session.")
        return last

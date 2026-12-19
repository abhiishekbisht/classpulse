"""Shared recorded and scripted frame-to-report session."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Protocol, TYPE_CHECKING
from enum import Enum
import json
import math
from pathlib import Path
from threading import Event
from time import monotonic, perf_counter
import uuid

from .behavior import extract_behavioral_features
from .calibration import CameraCalibration, DoorwayObserver
from .classroom_adaptation import ClassroomContextAdapter
from .detectors import Frame
from .evidence import EvidenceStore, is_pixel_image
from .fusion import physical_observations
from .intelligence import CandidateEvidence, PrimaryTeacherAssociation, RoleIntelligenceConfig, TeacherIntelligence
from .policy import Interval, Lecture, Policy, State
from .posture import PostureEstimator
from .pipeline_errors import failure_stage, log_failure, persist, public_error
from .presence import ObservationRow, VERSION, bind_observation, coverage_end
from .reporting import ReportService
from .repositories import StudioRepository
from .spatial import SpatialContext
from .tracking import AnonymousTrack, Detection, MIN_ROLE_CONFIDENCE, TrackManager, TrackingConfig, UltralyticsByteTrackAdapter, moving_out_of_view


if TYPE_CHECKING:
    from .progressive import PreviewChannel


class Phase(str, Enum):
    CREATED = "CREATED"
    READY = "READY"
    RUNNING = "RUNNING"
    FINALIZING = "FINALIZING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


def _confidence_band(confidence: float | None) -> str:
    if confidence is None:
        return "N/A"
    if confidence >= 0.90:
        return "green"
    if confidence >= 0.70:
        return "yellow"
    return "red"


def _revise_trailing_unknown(lecture: Lecture, streak_start: float, state: State) -> bool:
    """Revise contiguous trailing unknown observations without crossing other states."""
    if not lecture.intervals:
        return False
    changed = False
    tail: list[Interval] = []
    while lecture.intervals:
        item = lecture.intervals[-1]
        if item.end <= streak_start:
            break
        if item.state != State.UNKNOWN:
            # Never cross non-UNKNOWN (e.g. NO_DATA, PRESENT, INFERRED) intervals.
            lecture.intervals.extend(reversed(tail))
            return False
        lecture.intervals.pop()
        if item.start < streak_start:
            tail.append(Interval(streak_start, item.end, state))
            lecture.intervals.append(Interval(item.start, streak_start, State.UNKNOWN))
            changed = True
            break
        tail.append(Interval(item.start, item.end, state))
        changed = True
    for item in reversed(tail):
        if lecture.intervals and lecture.intervals[-1].state == item.state and lecture.intervals[-1].end == item.start:
            prev = lecture.intervals[-1]
            lecture.intervals[-1] = Interval(prev.start, item.end, item.state)
        else:
            lecture.intervals.append(item)
    return changed


class _SessionPersistence:
    """In-memory event sink for standalone inference and research sessions."""
    def __init__(self):
        self._events: list[dict] = []

    def save_session(self, snapshot):
        return None

    def sync(self, *args, **kwargs):
        return []

    def event(self, *args, **kwargs):
        session_id, key, kind, observed, confirmed, reference, provenance = args[:7]
        event = {
            "event_id": f"{session_id}:{key}",
            "session_id": session_id,
            "event_type": kind,
            "source_timestamp": observed,
            "confirmation_timestamp": confirmed,
            "evidence": reference,
            "provenance": provenance,
            "review_status": "pending",
        }
        if not any(item["event_id"] == event["event_id"] and item == event for item in self._events):
            self._events.append(event)
        return 1

    def events(self, session_id):
        return [dict(item) for item in self._events if item["session_id"] == session_id]

    def save_evidence(self, *args, **kwargs):
        return None

    def attach_evidence(self, *args, **kwargs):
        return None


class StudioSessionPersistence(_SessionPersistence):
    """Persist active Studio session lifecycle snapshots in PostgreSQL."""
    def __init__(self):
        super().__init__()
        self.repository = StudioRepository()

    def save_session(self, snapshot):
        self.repository.save_snapshot(snapshot)


class ObservationStore(Protocol):
    def append_batch(self, session_id: str, rows: list[ObservationRow]) -> None: ...
    def count(self, session_id: str) -> int: ...


class _InMemoryDetectionStore:
    def __init__(self):
        self.rows: dict[str, dict[int, dict]] = {}

    def append_batch(self, session_id, rows):
        session = self.rows.setdefault(session_id, {})
        for row in rows:
            session[int(row.get("seq", row.get("source_frame_index", 0)))] = dict(row)

    def count(self, session_id):
        return len(self.rows.get(session_id, {}))

    def query_window(self, session_id, *, start=0.0, end=None, limit=200, **kwargs):
        rows = sorted(self.rows.get(session_id, {}).values(), key=lambda r: r.get("elapsed", 0))
        rows = [r for r in rows if r.get("elapsed", 0) >= start and (end is None or r.get("elapsed", 0) <= end)]
        return rows[:max(1, min(limit, 20000))]

    def query_nearest(self, session_id, target_seconds, *, tolerance=.75, **kwargs):
        rows = self.rows.get(session_id, {}).values()
        closest = min(rows, key=lambda r: abs(r.get("source_video_seconds", 0) - target_seconds), default=None)
        return closest if closest and abs(closest.get("source_video_seconds", 0) - target_seconds) <= tolerance else None


class Session:
    def __init__(
        self,
        runtime: Path,
        duration: float,
        period: float,
        fusion,
        *,
        geometry: CameraCalibration | None = None,
        room="Unspecified",
        model="scripted",
        version="1",
        checksum=None,
        threshold=None,
        scripted=False,
        preliminary=False,
        tracking=True,
        contextual_role=True,
        on_publish: Callable[[dict[str, Any]], None] | None = None,
        role_confirmation_threshold: float = MIN_ROLE_CONFIDENCE,
        tracking_association_iou: float = .35,
        tracking_config: TrackingConfig | None = None,
        role_intelligence_config: RoleIntelligenceConfig | None = None,
        role_profile_id: str | None = None,
        camera_id: str | None = None,
        calibration_status: str | None = None,
        calibration_id: str | None = None,
        behavioral_diagnostics: bool = False,
        negative_evidence_seconds: float = 30.0,
        negative_evidence_min_samples: int = 10,
        evidence_allowed: bool = False,
        evidence_retention_days: int | None = None,
        evidence_valid_until: str | None = None,
        persistence=None,
        detection_store: ObservationStore | None = None,
        on_frame: Callable[[Frame, ObservationRow, float], None] | None = None,
        defer_completion: bool = False,
    ):
        self.policy = Policy(
            duration=duration,
            grace=min(300, duration),
            attendance_deadline=min(900, duration),
            end_grace=min(300, duration),
        )
        if not math.isfinite(period) or period <= 0:
            raise ValueError("Invalid sampling period")
        if not math.isfinite(role_confirmation_threshold) or not 0 <= role_confirmation_threshold <= 1:
            raise ValueError("Invalid role confirmation threshold")
        if not math.isfinite(tracking_association_iou) or not 0 <= tracking_association_iou <= 1:
            raise ValueError("Invalid tracking association threshold")
        if not math.isfinite(negative_evidence_seconds) or negative_evidence_seconds < 0:
            raise ValueError("Invalid negative evidence window")
        if negative_evidence_min_samples < 1:
            raise ValueError("Invalid negative evidence minimum sample count")
        self.tracking, self.contextual_role = tracking, contextual_role
        self.role_confirmation_threshold = role_confirmation_threshold
        self.tracking_association_iou = tracking_association_iou
        self.tracking_config = tracking_config or TrackingConfig(
            association_iou=tracking_association_iou,
            high_confidence_threshold=max(.10, role_confirmation_threshold),
        )
        self.role_intelligence_config = role_intelligence_config
        self.on_publish = on_publish
        self.source_end: float | None = None
        self.preview_channel: PreviewChannel | None = None
        self.backend_tracker: UltralyticsByteTrackAdapter | None = None
        self.root = runtime
        self.sync_punctuality: Callable[..., None] | None = None
        self.negative_evidence_seconds = float(negative_evidence_seconds)
        self.negative_evidence_min_samples = int(negative_evidence_min_samples)
        self.evidence_allowed = bool(evidence_allowed)
        self.evidence_retention_days = evidence_retention_days
        self.evidence_valid_until = evidence_valid_until

        calibration_reason = calibration_status
        requested_calibration_id = calibration_id or getattr(geometry, "calibration_id", None)
        if geometry is not None:
            usable, reason = geometry.usable(camera_id=camera_id)
            if not usable:
                geometry = None
                calibration_reason = reason
        self.period, self.fusion, self.geometry = period, fusion, geometry
        self.camera_id = camera_id
        self.behavioral_diagnostics = bool(behavioral_diagnostics)
        self.spatial_mode = bool(role_intelligence_config and role_intelligence_config.mode == "temporal_spatial")
        self.spatial_context = (
            SpatialContext(
                geometry,
                camera_id=camera_id,
                max_history=(role_intelligence_config.history_capacity if role_intelligence_config else 256),
                max_gap_seconds=(role_intelligence_config.freshness_seconds if role_intelligence_config else 2.0),
            )
            if self.spatial_mode or self.behavioral_diagnostics
            else None
        )
        self.spatial_status = (
            self.spatial_context.reason
            if self.spatial_context
            else calibration_status
            or ("calibration_available_profile_disabled" if geometry else "calibration_unavailable")
        )
        self.calibration_status = calibration_reason or self.spatial_status
        self.runtime = runtime
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.id = str(uuid.uuid4())
        self.phase = Phase.CREATED
        self.defer_completion = bool(defer_completion)
        self.cancel = Event()
        self.metadata: dict[str, Any] = dict(
            session_id=self.id,
            room=room,
            model=model,
            model_version=version,
            model_sha256=checksum,
            threshold=threshold,
            teacher="Unassigned",
            role_confirmation_threshold=role_confirmation_threshold,
            role_profile=role_profile_id or (role_intelligence_config.mode if role_intelligence_config else "baseline"),
            spatial_profile=self.spatial_mode,
            camera_id=camera_id,
            behavioral_diagnostics=self.behavioral_diagnostics,
            calibration_id=requested_calibration_id,
            calibration_status=self.calibration_status,
            schedule="Relative to scheduled start",
            scripted=scripted,
            lecture_id=self.id,
            classroom_id=room,
            subject="Unspecified subject",
            source_id=None,
            source_mode="synthetic_demo" if scripted else "recorded_neural",
            monitoring_mode="synthetic_demo" if scripted else "recorded_neural",
            mode="DEMO MODE — SCRIPTED OBSERVATIONS" if scripted else "REAL MODEL MODE — ACTUAL INFERENCE",
        )
        self.reports = ReportService(self.id, preliminary_minutes=10 if preliminary else None)
        self.ledger = persistence or _SessionPersistence()
        self.detection_store = detection_store or _InMemoryDetectionStore()
        self.on_frame = on_frame
        self._last_snapshot_saved = 0.0
        self.snapshot: dict[str, Any] = {}
        self.error: str | None = None
        self.event_refs = {}
        self.phase = Phase.READY

    def _evidence_store(self) -> EvidenceStore:
        return EvidenceStore(self.runtime)

    def _detection_store(self) -> ObservationStore:
        return self.detection_store

    def _report_context(self) -> dict[str, Any]:
        metadata = self.metadata.get("occurrence")
        occ = metadata if isinstance(metadata, dict) else {}
        return {
            "occurrence": dict(occ) if occ else None,
            "date": occ.get("date") or self.metadata.get("date"),
            "timezone": occ.get("timezone") or self.metadata.get("timezone"),
            "period": occ.get("period") or self.metadata.get("period"),
            "room": self.metadata.get("room") or occ.get("room"),
            "classroom_id": self.metadata.get("classroom_id") or occ.get("classroom_id"),
            "subject": self.metadata.get("subject") or occ.get("subject"),
            "teacher": self.metadata.get("teacher") or occ.get("teacher"),
            "scheduled_start": self.metadata.get("scheduled_start") or occ.get("start"),
            "scheduled_end": self.metadata.get("scheduled_end") or occ.get("end"),
            "capture_offset_seconds": occ.get("capture_offset_seconds"),
            "camera_id": self.metadata.get("camera_id"),
            "source_id": self.metadata.get("source_id"),
            "model": self.metadata.get("model"),
            "model_version": self.metadata.get("model_version"),
            "model_sha256": self.metadata.get("model_sha256"),
        }

    def run(self, frames: Iterable[Frame], *, frame_period: float | None = None) -> dict[str, Any]:
        if self.phase != Phase.READY:
            raise ValueError("Session has already started")
        self.phase = Phase.RUNNING
        try:
            self._process(frames, frame_period or self.period)
        except Exception as exc:
            self.mark_failed(exc, default_stage="inference")
            raise
        finally:
            close = getattr(frames, "close", None)
            if close:
                close()
        return self.snapshot

    def write(self, value: dict[str, Any]) -> None:
        self.snapshot = dict(value, **self.metadata, lifecycle=self.phase.value)
        if self.phase in (Phase.RUNNING, Phase.FINALIZING, Phase.COMPLETED, Phase.FAILED, Phase.CANCELLED):
            now = monotonic()
            if self.phase != Phase.RUNNING or now - self._last_snapshot_saved >= 1.0:
                persist(lambda: self.ledger.save_session(self.snapshot), session_id=self.id, stage="session_persistence")
                self._last_snapshot_saved = now
        if self.on_publish is not None:
            self.on_publish(self.snapshot)

    def mark_failed(self, exc: Exception, *, default_stage: str) -> None:
        stage = failure_stage(exc, default_stage)
        log_failure(self.id, stage, exc)
        self.phase = Phase.FAILED
        self.error = public_error(exc)
        self.metadata.update(report_ready=False, report_status="failed", report_error=self.error,
                             failure_stage=stage)
        self.snapshot = dict(self.snapshot, **self.metadata, lifecycle=self.phase.value, error=self.error)
        try:
            persist(lambda: self.ledger.save_session(self.snapshot), session_id=self.id, stage="session_persistence")
        except Exception as persist_error:
            log_failure(self.id, "failed_status_persistence", persist_error)

    def adopt_completion(self, snapshot: dict[str, Any]) -> None:
        """Publish the snapshot committed together with validated output metadata."""
        self.phase = Phase.COMPLETED
        self.snapshot = snapshot
        for key in ("report_status", "report_ready", "report_integrity", "report_validation",
                    "annotated_mp4_ready", "annotated_mp4_status"):
            if key in snapshot:
                self.metadata[key] = snapshot[key]
        if self.on_publish is not None:
            self.on_publish(snapshot)

    def _credit_fragment_samples(self, lecture: Lecture, track: AnonymousTrack, shape: Sequence[int], period: float) -> None:
        """Reclassify a directly sampled interior run once this fragment earns its role."""
        if not lecture.intervals:
            return
        tail = lecture.intervals[-1]
        if (
            tail.state != State.UNKNOWN
            or tail.end != track.last_seen
            or not tail.start <= track.first_seen < tail.end
        ):
            return
        geometry = self.geometry
        if geometry is None or geometry.entrance_exit_line is None:
            return
        line = geometry.entrance_exit_line
        sign = 1 if line.positive_direction == "entry" else -1
        previous = track.first_seen
        for obs in track.observations:
            x, _, r, bottom = obs.box
            foot = ((x + r) / (2 * shape[1]), bottom / shape[0])
            inside = geometry.in_teaching_zone(foot) or geometry.in_seating_zone(foot)
            if (
                obs.confidence < MIN_ROLE_CONFIDENCE
                or obs.timestamp - previous > period + 1e-8
                or sign * line.signed_side(foot) <= 0
                or not inside
            ):
                return
            previous = obs.timestamp
        lecture.intervals.pop()
        if tail.start < track.first_seen:
            lecture.add(tail.start, track.first_seen, State.UNKNOWN)
        lecture.add(track.first_seen, tail.end, State.PRESENT)
        lecture.revisions.append(dict(start=track.first_seen, end=tail.end, state="present",
                                      basis="verified_fragment_history", confirmed_at=track.last_seen))

    def _process(self, frames: Iterable[Frame], frame_period: float) -> None:
        from .core.config import load_classpulse_config, teacher_tier

        period, duration, geometry = self.period, self.policy.duration, self.geometry
        performance = getattr(self.fusion, "performance", None)
        temporal_policy = getattr(performance, "configuration", {}).get("temporal_policy")
        present_floor = (temporal_policy or load_classpulse_config())["presence"]["teacher_present_conf"]
        lecture = Lecture(self.policy)
        doors, crossings = {}, {}
        exit_track = None
        exit_verified_at = None
        last_disputed = {}
        recovered_returns = {}
        outside_track = first_observation = doorway_entry = role_confirmed_at = latest_track = None
        arrival_basis = None
        exit_confirmed_without_doorway = False
        tracker = TrackManager(config=self.tracking_config)
        posture_estimator = PostureEstimator()
        context_adapter = ClassroomContextAdapter()
        latest_spatial = {}
        latest_behavioral = {}
        spatial_overhead_ms = 0.0
        behavioral_overhead_ms = 0.0
        doorway_status = {}
        teacher_intelligence = TeacherIntelligence(
            window_seconds=self.tracking_config.source_observation_freshness_seconds,
            minimum_confidence=.43,
            ambiguity_margin=self.tracking_config.reassociation_ambiguity_margin,
            minimum_samples=self.tracking_config.confirmation_observations,
            history_capacity=self.tracking_config.max_track_history,
            config=self.role_intelligence_config,
        )
        latest_role_decision = {
            "status": "unknown_no_candidate",
            "reason": "insufficient_teacher_evidence",
            "track_id": None,
            "heuristic_score": 0.0,
            "candidates": {},
        }
        primary = PrimaryTeacherAssociation()
        persistent_primary = self.contextual_role and self.tracking_config.allow_track_recovery
        pending = None
        last_role_score = None
        last_role_detected = None
        last_raw_score = None
        last_raw_detected = None
        last_raw_box = None
        last_sub_threshold = 0
        last_detections: list[dict] = []
        last_frame_size: tuple[int | None, int | None] = (None, None)
        last_pts_seconds: float | None = None
        recent_frames: deque[dict] = deque(maxlen=60)
        detection_batch: list[dict] = []
        detection_seq = 0
        persisted_detection_count = 0
        last_end = 0.
        previous = -1.
        last_flush = -1.
        persisted = []

        # Negative-evidence tracking (F05): never treat brief missing detections as absence.
        empty_streak_start: float | None = None
        empty_streak_samples = 0
        empty_streak_packet: Frame | None = None
        negative_evidence_confirmed = False

        # Bounded frame cache for permitted evidence capture (F09).
        candidate_packets: dict[float, Frame] = {}
        captured_evidence: dict[tuple[str, str, float], dict] = {}
        evidence_by_report: dict[str, list[dict]] = {}
        latest_packet: Frame | None = None

        def remember_packet(ts: float, packet: Frame) -> None:
            if not self.evidence_allowed or not is_pixel_image(packet.image):
                return
            key = round(float(ts), 6)
            candidate_packets[key] = packet
            if len(candidate_packets) > 8:
                # Retain the earliest 4 candidate frames and drop stale middle entries.
                oldest = sorted(candidate_packets)[4]
                candidate_packets.pop(oldest, None)

        def capture_report_evidence(synced_records: list[dict], now: float, current_packet: Frame | None) -> bool:
            if not self.evidence_allowed:
                return False
            attached_any = False
            store = self._evidence_store()
            source_id = self.metadata.get("source_id")
            source_mode = self.metadata.get("source_mode", "recorded_neural")

            def ensure_frame(record: dict, role: str, target_ts: float, pkt: Frame | None) -> None:
                nonlocal attached_any
                if pkt is None or not is_pixel_image(pkt.image):
                    return
                rid = record["report_id"]
                dedup_key = (rid, role, round(float(target_ts), 6))
                if dedup_key in captured_evidence:
                    return
                saved = store.save_frame(
                    session_id=self.id,
                    report_id=rid,
                    report_revision=record["revision"],
                    frame_role=role,
                    event_type=record["report"]["type"],
                    source_timestamp=target_ts,
                    image=pkt.image,
                    source_pts_seconds=getattr(pkt, "source_pts_seconds", None),
                    frame_index=pkt.identifier,
                    recording_id=source_id,
                    source_mode=source_mode,
                    retention_days=self.evidence_retention_days,
                    valid_until=self.evidence_valid_until,
                )
                self.ledger.save_evidence(saved)
                self.ledger.attach_evidence(rid, saved)
                captured_evidence[dedup_key] = saved
                evidence_by_report.setdefault(rid, []).append(saved)
                attached_any = True

            for record in synced_records:
                rep = record["report"]
                rtype = rep.get("type")
                status = rep.get("status")
                if rtype == "Class Start Report":
                    if status == "Late start":
                        ev_t = rep.get("event_at")
                        conf_t = rep.get("confirmed_at")
                        if isinstance(ev_t, (int, float)):
                            ensure_frame(record, "event", ev_t, candidate_packets.get(round(float(ev_t), 6)))
                        if isinstance(conf_t, (int, float)):
                            pkt = candidate_packets.get(round(float(conf_t), 6)) or (
                                current_packet if current_packet and abs(current_packet.timestamp - conf_t) <= 1e-6 else None
                            )
                            ensure_frame(record, "confirmation", conf_t, pkt)
                    elif status == "Not attended":
                        if empty_streak_packet is not None:
                            ensure_frame(record, "absence_window_start", empty_streak_packet.timestamp, empty_streak_packet)
                        if (
                            current_packet is not None
                            and is_pixel_image(current_packet.image)
                            and last_raw_detected is False
                            and empty_streak_start is not None
                        ):
                            ensure_frame(record, "confirmation", current_packet.timestamp, current_packet)
                elif rtype == "Early End Report":
                    ev_t = rep.get("event_at")
                    conf_t = rep.get("confirmed_at")
                    ret_t = rep.get("return_at")
                    if isinstance(ev_t, (int, float)):
                        ensure_frame(record, "event", ev_t, candidate_packets.get(round(float(ev_t), 6)))
                    if isinstance(conf_t, (int, float)):
                        pkt = candidate_packets.get(round(float(conf_t), 6)) or (
                            current_packet if current_packet and abs(current_packet.timestamp - conf_t) <= 1e-6 else None
                        )
                        ensure_frame(record, "confirmation", conf_t, pkt)
                    if isinstance(ret_t, (int, float)):
                        ensure_frame(record, "return", ret_t, candidate_packets.get(round(float(ret_t), 6)))
            return attached_any

        def flush_detections() -> None:
            nonlocal persisted_detection_count
            if not detection_batch:
                return
            persist(lambda: self._detection_store().append_batch(self.id, detection_batch),
                    session_id=self.id, stage="observation_persistence")
            persisted_detection_count += len(detection_batch)
            detection_batch.clear()


        def publish(now, role_score, role_detected, *, sampled=False, raw_detected=None, raw_score=None, raw_box=None, sub_threshold=0, detections=None, frame_size=(None, None), source_video_seconds=None):
            pub_started = perf_counter()
            flush_detections()
            result = lecture.snapshot(now)
            result["presence_ledger"] = dict(
                version=VERSION, intervals=result["intervals"], revisions=list(lecture.revisions),
                arrival_at=lecture.first_seen, arrival_confirmed_at=lecture.confirmed_at,
                departures=[dict(row) for row in lecture.exits],
            )
            frame_detected = raw_detected if sampled else None
            frame_conf = raw_score if sampled else None
            _pct = round(frame_conf * 100.0, 1) if frame_conf is not None else None
            _is_yes = bool(frame_detected) and (frame_conf is None or frame_conf >= present_floor)
            teacher_present = "N/A" if frame_detected is None else ("YES" if _is_yes else "NO")
            _tier_info = teacher_tier(frame_conf) if _is_yes else None
            active = (tracker.tracks.get(latest_track)
                      if latest_track and (role_detected or (pending and pending[1] == State.INFERRED)) else None)
            frame_detections = list(detections or []) if sampled else []
            fw, fh = frame_size if sampled else last_frame_size
            result.update(
                first_teacher_observation=first_observation,
                doorway_entry=doorway_entry,
                role_confirmed_at=role_confirmed_at,
                arrival_basis=arrival_basis,
                track_id=active.track_id if active else None,
                observation_state=pending[1].value if (sampled and pending) else "no_data",
                recent_frames=list(recent_frames),
                detection_history_count=persisted_detection_count + len(detection_batch),
                negative_evidence={
                    "confirmed": negative_evidence_confirmed,
                    "rule": "consecutive_healthy_empty_frames",
                    "required_seconds": self.negative_evidence_seconds,
                    "required_samples": self.negative_evidence_min_samples,
                    "streak_seconds": (now - empty_streak_start) if empty_streak_start is not None else 0.0,
                    "streak_samples": empty_streak_samples,
                    "field_validated": False,
                    "limitation": "Healthy zero detections verify frame/continuity coverage only; classroom specificity requires field validation (F03/F05).",
                },
                classroom_priors=context_adapter.derive_priors(),
                frame=dict(
                    teacher_present=teacher_present,
                    teacher_present_bool=bool(_is_yes) if frame_detected is not None else False,
                    raw_teacher_present=teacher_present,
                    confidence=frame_conf,
                    highest_box_confidence=frame_conf,
                    confidence_percent=_pct,
                    confidence_int=int(round(_pct)) if (_is_yes and _pct is not None) else None,
                    confidence_color=_confidence_band(frame_conf),
                    tier=_tier_info["name"] if _tier_info else None,
                    bounding_box_xyxy=list(raw_box) if (frame_detected and raw_box is not None) else None,
                    detections=frame_detections,
                    frame_width=fw,
                    frame_height=fh,
                    source_video_seconds=source_video_seconds if sampled else None,
                    role_confirmed=bool(role_detected) if sampled else False,
                    confirmed_role_confidence=role_score if (sampled and role_detected) else None,
                    confirmed_role_track_id=active.track_id if (sampled and role_detected and active) else None,
                    camera_health="healthy" if sampled else "no_data",
                    sub_threshold_candidates=sub_threshold if sampled else 0,
                ),
            )
            if sampled and recent_frames:
                result["frame"]["observation"] = recent_frames[-1]["observation"]
            result["role_decision"] = latest_role_decision
            if persistent_primary:
                result["primary_teacher"] = dict(
                    state=primary.status, track_id=primary.track_id, last_direct=primary.last_direct,
                    last_supported=primary.last_supported,
                )
            result["spatial_evidence"] = dict(
                status=self.spatial_status,
                profile_enabled=self.spatial_mode,
                camera_id=self.camera_id,
                calibration_id=self.metadata.get("calibration_id"),
                latest=latest_spatial,
                processing_overhead_ms=spatial_overhead_ms,
                doorway_by_track=doorway_status,
            )
            result["behavioral_evidence"] = dict(
                enabled=self.behavioral_diagnostics,
                role_fusion=False,
                reason=("diagnostic_only_no_role_discrimination_established" if self.behavioral_diagnostics else "disabled"),
                by_track=latest_behavioral,
                processing_overhead_ms=behavioral_overhead_ms,
            )
            result["track_lineage"] = (
                dict(
                    session_id=self.id,
                    track_id=active.track_id,
                    parent_track_id=active.parent_id,
                    transition=active.transition,
                )
                if active
                else None
            )
            if hasattr(self.fusion, "metrics_snapshot"):
                perf_obj = getattr(self.fusion, "performance", None)
                if perf_obj is not None:
                    if hasattr(frames, "queue_wait_ms") and hasattr(frames, "dropped_frames") and hasattr(perf_obj, "record_pacing"):
                        perf_obj.record_pacing(queue_wait_ms=getattr(frames, "queue_wait_ms", 0.0),
                                               dropped_frames=getattr(frames, "dropped_frames", 0))
                    if hasattr(perf_obj, "record_publish_delay"):
                        perf_obj.record_publish_delay((perf_counter() - pub_started) * 1000.0)
                result["performance"] = self.fusion.metrics_snapshot()
            result["reports"] = [
                dict(r.report, evidence_event=self.event_refs.get(r.report["event_at"]))
                for r in self.reports.refresh(lecture, now)
            ]
            if self.metadata.get("standalone"):
                result["reports"] = []
                result["start_status"] = result["end_status"] = None
            for report in result["reports"]:
                if report.get("return_at") in recovered_returns:
                    report["return_attribution"] = recovered_returns[report["return_at"]]
            if self.phase == Phase.COMPLETED:
                present_s = result["totals"]["present"] + result["totals"]["inferred"]
                result["reports"].append(
                    dict(
                        type="Final lecture summary",
                        status=result["criterion"],
                        criterion=result["criterion"],
                        event_at=now,
                        confirmed_at=now,
                        generated_at=now,
                        totals=result["totals"],
                        duration=duration,
                        duration_minutes=round(duration / 60.0, 2),
                        present_seconds=present_s,
                        present_minutes=round(present_s / 60.0, 2),
                        presence_ratio=result["presence_ratio"],
                        presence_percent=round(result["presence_ratio"] * 100.0, 2),
                        estimated_presence_ratio=result["estimated_presence_ratio"],
                        upper_ratio=result["upper_ratio"],
                        start_status=result["start_status"],
                        end_status=result["end_status"],
                        first_seen=result["first_seen"],
                        actual_start=result["first_seen"] if result["first_seen"] is not None else result["start_status"],
                        arrival_basis=arrival_basis,
                    )
                )
            nonlocal persisted
            if result["reports"] != persisted:
                report_ctx = self._report_context()
                report_ctx["negative_evidence"] = {
                    "confirmed": negative_evidence_confirmed,
                    "field_validated": False,
                    "exit_confirmed_without_doorway": exit_confirmed_without_doorway,
                }
                synced = self.ledger.sync(
                    self.id,
                    result["reports"],
                    lecture_id=self.metadata.get("lecture_id", self.id),
                    source_mode=self.metadata.get("source_mode", "unknown"),
                    context=report_ctx,
                )
                capture_report_evidence(synced, now, latest_packet)
                persisted = [dict(row) for row in result["reports"]]
            self.write(result)

        previous_detected = previous_state = previous_raw_detected = previous_confidence_band = None
        publish(0, None, None, sampled=False)
        def preserve_decoder_tail():
            try:
                yield from frames
            except Exception:
                flush_detections()
                raise

        for packet in preserve_decoder_tail():
            if self.cancel.is_set():
                break
            period = self.period
            t, frame = packet.timestamp, packet.image
            shape = getattr(frame, "shape", ())
            if len(shape) < 2:
                raise ValueError("A sampled frame needs image dimensions")
            height, width = int(shape[0]), int(shape[1])
            latest_packet = packet
            if t <= previous:
                raise ValueError("Sample timestamps must strictly increase")
            if t >= duration:
                break
            if previous >= 0 and t - previous > self.tracking_config.interruption_gap_seconds:
                doors.clear()
                crossings.clear()
                for old_track_id in list(tracker.tracks):
                    if self.spatial_context:
                        self.spatial_context.invalidate(old_track_id)
                latest_spatial.clear()
                latest_behavioral.clear()
                doorway_status.clear()
                tracker.tracks.clear()
                posture_estimator.reset()
                teacher_intelligence.reset_role()
                exit_track = latest_track = None
                primary = PrimaryTeacherAssociation()
                reset_backend = getattr(getattr(self, "backend_tracker", None), "reset", None)
                if reset_backend:
                    reset_backend()
                outside_track = None
                empty_streak_start = None
                empty_streak_samples = 0
                empty_streak_packet = None
                negative_evidence_confirmed = False
            deadlines = (self.policy.attendance_deadline, self.reports.preliminary_seconds)
            crossed_deadline = any(d is not None and previous < d <= t for d in deadlines)
            previous = t
            if pending is None and t > 0:
                lecture.add(0, t, State.NO_DATA)
            event_this_frame = False
            fused = self.fusion.predict(packet)

            # Raw frame-level detector outputs separated from confirmed role (F05).
            eligible_boxes = [row.teacher for row in fused if row.role_eligible]
            raw_detected = bool(eligible_boxes)
            highest_box = max(eligible_boxes, key=lambda b: b.confidence) if eligible_boxes else None
            raw_score = highest_box.confidence if highest_box is not None else None
            raw_box = highest_box.box if highest_box is not None else None
            sub_threshold = sum(
                1 for row in self.fusion.raw_teacher_candidates if row.confidence < self.role_confirmation_threshold
            )
            last_raw_detected = raw_detected
            last_raw_score = raw_score
            last_raw_box = raw_box
            last_sub_threshold = sub_threshold

            tracking_fused, people = physical_observations(fused, self.fusion.unmatched_people)
            candidates = [
                Detection(
                    t,
                    row.person.box if row.person else row.teacher.box,
                    row.teacher.confidence,
                    row.teacher.track_id,
                    ambiguous=row.ambiguous,
                    role_eligible=row.role_eligible,
                    person_confidence=row.person.confidence if row.person else None,
                    person_box=row.person.box if row.person else None,
                    teacher_box=row.teacher.box,
                )
                for row in tracking_fused
            ]
            direct_count = len(candidates)
            candidates.extend(
                Detection(t, p.box, 0., p.track_id, role="person", role_eligible=False,
                          person_confidence=p.confidence, person_box=p.box)
                for p in people
            )
            prior_ids = set(tracker.tracks)
            if not self.tracking:
                tracker.tracks.clear()
            tracking_started = perf_counter()
            backend = getattr(self, "backend_tracker", None)
            if backend is not None:
                candidates = backend.update(candidates, image=frame)
            extended_gap = bool(
                self.role_intelligence_config
                and self.role_intelligence_config.track_presence_short_gap_seconds == 3.
                and primary.gap_started_at is not None
                and primary.last_supported is not None
                and t - primary.last_supported <= 3.
            )
            tracked = tracker.update(candidates, timestamp=t,
                                     occluded_primary=primary.track_id if extended_gap else None)
            for tr in tracked:
                if tr.observations:
                    context_adapter.observe(
                        tr.track_id,
                        tr.observations[-1].box,
                        width,
                        height,
                        is_new_track=(tr.first_seen == t),
                    )
            tracking_ms = (perf_counter() - tracking_started) * 1000
            performance = getattr(getattr(self.fusion, "performance", None), "add_tracking", None)
            if performance:
                active_count = len(tracker.tracks)
                lost_count = sum(track.last_seen < t for track in tracker.tracks.values())
                history_count = sum(len(track.observations) for track in tracker.tracks.values())
                performance(tracking_ms, active_count=active_count, lost_count=lost_count, history_count=history_count)
            for retired_id in prior_ids - tracker.tracks.keys():
                teacher_intelligence.invalidate(retired_id)
                posture_estimator.reset(retired_id)
                if self.spatial_context:
                    self.spatial_context.invalidate(retired_id)
                latest_behavioral.pop(retired_id, None)
                latest_spatial.pop(retired_id, None)
                doorway_status.pop(retired_id, None)
                if retired_id == latest_track:
                    latest_track = None
            if exit_track is not None and exit_verified_at is not None and t - exit_verified_at > teacher_intelligence.window_seconds:
                exit_track = None
            # Fragment links require an unopposed trajectory throughout the handoff.
            if len(tracked[:direct_count]) > 1:
                for track in tracker.tracks.values():
                    track.parent_id = None
                if exit_track not in {track.track_id for track in tracked}:
                    exit_track = None
            for track in tracked:
                if track.transition == "provisional_reset" and track.first_seen == t:
                    teacher_intelligence.invalidate(track.track_id)
                    doors.pop(track.track_id, None)
                    crossings.pop(track.track_id, None)
            evidence = []
            for track, candidate in zip(tracked[:direct_count], tracking_fused, strict=True):
                observation = track.observations[-1]
                left, top, right, bottom = observation.box
                foot = ((left + right) / (2 * width), bottom / height)
                if geometry and geometry.in_ignore_region(foot):
                    continue
                in_zone = bool(geometry and geometry.in_teaching_zone(foot))
                in_desk = bool(geometry and geometry.in_teacher_desk(foot))
                in_board = bool(geometry and geometry.in_board_area(foot))
                spatial = None
                if self.spatial_context:
                    spatial_started = perf_counter()
                    spatial = self.spatial_context.observe(track.track_id, t, observation.box, width, height)
                    spatial_overhead_ms += (perf_counter() - spatial_started) * 1000
                    latest_spatial[track.track_id] = dict(
                        reason=spatial.reason,
                        available=spatial.available,
                        point=spatial.point,
                        zones=list(spatial.zone_membership),
                        time_in_zones=spatial.time_in_zones,
                        transitions=spatial.transitions,
                        teaching_area_image_distance=spatial.distance_to_teaching_area_image,
                        student_area_image_distance=spatial.distance_to_student_area_image,
                        entry_exit_proximity_image=spatial.entry_exit_proximity_image,
                        student_area=spatial.student_area,
                        occlusion_fraction=spatial.occlusion_fraction,
                        freshness_seconds=spatial.freshness_seconds,
                        reliability=spatial.reliability,
                    )
                behavioral = None
                if self.behavioral_diagnostics:
                    continuity_reliable = not track.ambiguous and not (
                        track.first_seen == t and track.transition in {"fragment", "provisional_reset", "discontinuity"}
                    )
                    behavior_started = perf_counter()
                    behavioral = extract_behavioral_features(
                        track.observations,
                        width=width,
                        height=height,
                        timestamp=t,
                        max_gap_seconds=self.tracking_config.interruption_gap_seconds,
                        max_observations=self.tracking_config.max_track_history,
                        continuity_reliable=continuity_reliable,
                        occlusion_fraction=spatial.occlusion_fraction if spatial and spatial.available else 0.0,
                    )
                    behavior_ms = (perf_counter() - behavior_started) * 1000
                    behavioral_overhead_ms += behavior_ms
                    latest_behavioral[track.track_id] = behavioral.to_dict()
                    recorder = getattr(getattr(self.fusion, "performance", None), "add_behavior", None)
                    if recorder:
                        recorder(behavior_ms, history_count=behavioral.observation_count)
                if geometry and geometry.entrance_exit_line and observation.confidence >= MIN_ROLE_CONFIDENCE and not track.ambiguous:
                    if track.track_id not in doors:
                        doors[track.track_id] = DoorwayObserver(
                            geometry.entrance_exit_line,
                            doorway_region=geometry.entry_exit_doorway,
                        )
                    reset_fragment = track.first_seen == t and track.transition in {
                        "fragment",
                        "discontinuity",
                        "provisional_reset",
                    }
                    event = doors[track.track_id].update(t, foot, continuity_reliable=not reset_fragment)
                    doorway_status[track.track_id] = doors[track.track_id].state
                    if event:
                        crossings.setdefault(track.track_id, deque(maxlen=8)).append(event)
                if self.role_intelligence_config and self.role_intelligence_config.mode in {"temporal", "temporal_spatial", "adaptive_v2", "adaptive_v3"}:
                    is_v2 = self.role_intelligence_config.mode in {"adaptive_v2", "adaptive_v3"}
                    prev_conf = track.track_id == (primary.track_id if persistent_primary else latest_track)
                    conf_floor = self.role_intelligence_config.retention_confidence_floor if (is_v2 and prev_conf) else min(self.tracking_config.high_confidence_threshold, self.role_confirmation_threshold)
                    reliable_continuity = not (
                        track.first_seen == t and track.transition in {"fragment", "provisional_reset", "discontinuity"}
                    )
                    effective_ambiguous = track.ambiguous
                    valid_role_candidate = (
                        (candidate.role_eligible or (is_v2 and prev_conf))
                        and not effective_ambiguous
                        and observation.confidence >= (conf_floor if (is_v2 and prev_conf) else self.tracking_config.high_confidence_threshold)
                        and observation.confidence >= (conf_floor if (is_v2 and prev_conf) else self.role_confirmation_threshold)
                    )
                    zones = set(spatial.zone_membership) if spatial and spatial.available else set()
                    spatial_hint = 0.0
                    if "teaching_zone" in zones or "teacher_desk" in zones or in_desk or in_board:
                        spatial_hint = .5
                    if any(z.startswith("movement_corridor_") for z in zones):
                        spatial_hint = max(spatial_hint, .25)
                    presenter_ambiguity = bool(spatial and spatial.student_area and "teaching_zone" in zones)
                    if spatial_hint == 0.0 and not presenter_ambiguity:
                        foot_pt = ((float(observation.box[0]) + float(observation.box[2])) / (2.0 * width), float(observation.box[3]) / height)
                        spatial_hint = context_adapter.prior_hint(foot_pt)
                    posture = posture_estimator.estimate(track.track_id, t, observation.box, width, height)
                    other_compact = 0
                    other_total = 0
                    for other_tr in tracked:
                        if other_tr.track_id == track.track_id or not other_tr.observations:
                            continue
                        ob = other_tr.observations[-1].box
                        ow = max(1e-3, float(ob[2]) - float(ob[0]))
                        oh = max(1e-3, float(ob[3]) - float(ob[1]))
                        other_total += 1
                        if (oh / ow) <= 1.35:
                            other_compact += 1
                    seated_contrast = (
                        min(1.0, (other_compact / other_total) * posture.standing_cue)
                        if (other_total >= 3 and posture.standing_cue >= 0.55)
                        else 0.0
                    )
                    beh_hint = (
                        0.5
                        if (behavioral and behavioral.available and (
                            behavioral.spatial_coverage_cells >= 2
                            or (behavioral.total_stationary_observed_seconds >= 3.0 and (in_zone or in_desk or in_board))
                        ))
                        else 0.0
                    )
                    lec_hint = 0.5 if self.metadata.get("lecture_id") else 0.0
                    evidence.append(
                        CandidateEvidence(
                            track.track_id,
                            t,
                            observation.confidence,
                            teaching_zone=in_zone or in_desk or in_board,
                            role_hint=1,
                            continuity_reliable=reliable_continuity and not effective_ambiguous,
                            spatial_reliability=spatial.reliability if spatial and spatial.available else 1.0,
                            spatial_hint=0.0 if presenter_ambiguity else spatial_hint,
                            posture_hint=posture.posture_hint,
                            posture_label=posture.posture_label,
                            contradictory=not valid_role_candidate,
                            competing=effective_ambiguous,
                            teacher_desk=in_desk,
                            board_area=in_board,
                            lecture_context_hint=lec_hint,
                            behavior_hint=beh_hint,
                            previously_confirmed=prev_conf,
                            seated_crowd_contrast=seated_contrast,
                            box_height_fraction=min(1., (bottom - top) / height) if bottom > top else None,
                        )
                    )
                    if not valid_role_candidate:
                        continue
                elif (
                    track.ambiguous
                    or not candidate.role_eligible
                    or observation.confidence < self.tracking_config.high_confidence_threshold
                    or observation.confidence < self.role_confirmation_threshold
                ):
                    continue
                if not (self.role_intelligence_config and self.role_intelligence_config.mode in {"temporal", "temporal_spatial", "adaptive_v2", "adaptive_v3"}):
                    evidence.append(CandidateEvidence(track.track_id, t, observation.confidence, teaching_zone=in_zone, role_hint=1))
                active_floor = (
                    self.role_intelligence_config.retention_confidence_floor
                    if (self.role_intelligence_config and self.role_intelligence_config.mode in {"adaptive_v2", "adaptive_v3"} and latest_track == track.track_id)
                    else MIN_ROLE_CONFIDENCE
                )
                if observation.confidence < active_floor:
                    doors.pop(track.track_id, None)
                    crossings.pop(track.track_id, None)
                    track.parent_id = None
                    if exit_track == track.track_id:
                        exit_track = None
                    continue
            if persistent_primary and primary.track_id and geometry and geometry.entrance_exit_line:
                supported = next((tr for tr in tracked[direct_count:]
                                  if tr.track_id == primary.track_id and not tr.ambiguous), None)
                if supported is not None:
                    left, _, right, bottom = supported.observations[-1].box
                    foot = ((left + right) / (2 * width), bottom / height)
                    if not geometry.in_ignore_region(foot):
                        door = doors.setdefault(supported.track_id, DoorwayObserver(
                            geometry.entrance_exit_line, doorway_region=geometry.entry_exit_doorway,
                        ))
                        event = door.update(t, foot, continuity_reliable=supported.transition != "recovered")
                        doorway_status[supported.track_id] = door.state
                        if event:
                            crossings.setdefault(supported.track_id, deque(maxlen=8)).append(event)
            for expired in doors.keys() - tracker.tracks.keys():
                del doors[expired]
                crossings.pop(expired, None)
                doorway_status.pop(expired, None)
            if self.spatial_context:
                for spatial_track, details in list(latest_spatial.items()):
                    age = self.spatial_context.freshness(spatial_track, t)
                    details["freshness_seconds"] = age
                    if details.get("available") and (age is None or age > self.spatial_context.max_gap_seconds):
                        details["reason"] = "spatial_evidence_stale"
            if self.behavioral_diagnostics:
                for behavior in latest_behavioral.values():
                    last_seen = behavior.get("last_observation_timestamp")
                    age = max(0.0, t - last_seen) if last_seen is not None else None
                    behavior["freshness_seconds"] = age
                    if age is None or age > self.tracking_config.interruption_gap_seconds:
                        behavior["available"] = False
                        behavior["reason"] = "behavior_evidence_stale"
            role_started = perf_counter()
            decision = teacher_intelligence.update(t, evidence)
            role_elapsed = (perf_counter() - role_started) * 1000
            role_recorder = getattr(getattr(self.fusion, "performance", None), "add_role", None)
            if role_recorder:
                role_recorder(role_elapsed)
            latest_role_decision = {
                "status": decision.status,
                "reason": decision.reason,
                "track_id": decision.track_id,
                "heuristic_score": decision.confidence,
                "candidates": decision.evidence
                or {track_id: {"heuristic_role_score": score} for track_id, score in decision.candidate_scores.items()},
            }
            if (decision.status == "unknown_competing_candidates" and self.contextual_role
                    and (not persistent_primary or primary.track_id is None)):
                if not (self.role_intelligence_config and self.role_intelligence_config.mode == "temporal"):
                    teacher_intelligence.reset_role()
                exit_track = None
                for track in tracked:
                    track.parent_id = None
                for candidate in evidence:
                    last_disputed[candidate.track_id] = t
                    crossings.pop(candidate.track_id, None)
                    doors.pop(candidate.track_id, None)
            for expired in last_disputed.keys() - tracker.tracks.keys():
                del last_disputed[expired]
            selected = next((track for track in tracked[:direct_count]
                             if track.track_id == decision.track_id and not track.ambiguous), None)
            direct_support = selected is not None
            current_primary_observed = False
            presence_reason = decision.reason
            gap_start = None
            if persistent_primary:
                role_config = teacher_intelligence.config
                track_aware = role_config.track_presence_smoothing_seconds > 0
                acquired = selected
                primary.seen_while_supported.intersection_update(tracker.tracks)
                if primary.track_id is None:
                    if selected is not None and any(
                        ev.track_id == selected.track_id and not ev.contradictory for ev in evidence
                    ):
                        primary.acquire(selected.track_id, t)
                        if track_aware:
                            _, presence_reason = primary.evaluate_current(
                                selected, t, role_config, direct_threshold=self.role_confirmation_threshold)
                    else:
                        selected = None
                        if primary.status != "departed":
                            primary.status = "acquiring" if evidence else "searching"
                    direct_support = selected is not None
                else:
                    historical = tracker.tracks.get(primary.track_id)
                    selected = next((track for track in tracked if track.track_id == primary.track_id
                                     and not track.ambiguous), None)
                    direct_support = False
                    if selected is None and track_aware:
                        presence_reason = "physical_correspondence_unverified" if tracked else "physical_track_unobserved"
                    if selected is not None:
                        obs = selected.observations[-1]
                        left, _, right, bottom = obs.box
                        foot = ((left + right) / (2 * width), bottom / height)
                        ignored = geometry is not None and geometry.in_ignore_region(foot)
                        current_primary_observed = not ignored and obs.association_score is not None
                        if track_aware and not ignored:
                            role_state, presence_reason = primary.evaluate_current(
                                selected, t, role_config, direct_threshold=self.role_confirmation_threshold)
                            direct_support = role_state == State.PRESENT
                            physical_support = role_state == State.INFERRED
                            gap_start = primary.recovered_gap_at
                            if primary.track_id is None:
                                teacher_intelligence.invalidate(selected.track_id)
                        elif track_aware:
                            physical_support = False
                            presence_reason = "outside_monitoring_geometry"
                        else:
                            direct_support = (not ignored and obs.teacher_confidence is not None
                                              and obs.teacher_confidence >= role_config.retention_confidence_floor)
                            physical_support = (current_primary_observed and primary.last_direct is not None
                                                and t - primary.last_direct <= role_config.tracked_continuity_hold_seconds)
                            if direct_support or physical_support:
                                primary.observe(t, direct=direct_support, recovered=selected.transition == "recovered")
                        if not (direct_support or physical_support):
                            selected = None
                    if selected is None:
                        # A gap through a competing or ambiguous detection is never bridged.
                        competing_teacher_present = any(
                            tr.track_id != primary.track_id
                            and tr.observations
                            and tr.last_seen == t
                            and (
                                (tr.observations[-1].teacher_confidence or 0.0) >= self.role_confirmation_threshold
                                or (tr.ambiguous and (tr.observations[-1].teacher_confidence or 0.0) >= MIN_ROLE_CONFIDENCE)
                            )
                            for tr in tracked
                        ) or any(
                            c.confidence >= self.role_confirmation_threshold
                            for c in self.fusion.raw_teacher_candidates
                        )
                        if (
                            track_aware
                            and not competing_teacher_present
                            and role_config.track_presence_debounce_seconds > 0
                            and primary.role_evidence is not None
                            and primary.role_evidence >= role_config.minimum_confidence
                            and primary.last_supported is not None
                            and 0 < (t - primary.last_supported) <= role_config.track_presence_debounce_seconds
                            and historical is not None
                            and not historical.ambiguous
                        ):
                            selected = historical
                            direct_support = False
                            physical_support = True
                            presence_reason = "temporal_debounce_hold"
                        else:
                            primary.miss(
                                t,
                                max(self.tracking_config.occlusion_tolerance_seconds,
                                    3. if role_config.track_presence_short_gap_seconds == 3.
                                    else self.tracking_config.occlusion_tolerance_seconds),
                                gap_eligible=track_aware and not competing_teacher_present,
                            )
                        if primary.gap_started_at is not None:
                            presence_reason = "temporarily_unobserved"
                        if (historical is not None and historical.last_seen < t
                                and t - historical.last_seen > self.tracking_config.occlusion_tolerance_seconds
                                and moving_out_of_view(historical, width, height)):
                            # Leaving the image ends this association. Classroom
                            # departure still requires the existing separate evidence.
                            primary.leave_view()
                            teacher_intelligence.reset_role()
                            latest_track = None
                            latest_role_decision.update(status="temporarily_uncertain", reason="primary_left_camera_view")
                        elif (
                            getattr(self, "v3_reacquisition", True)
                            and track_aware
                            and acquired is not None
                            and not acquired.ambiguous
                            and primary.last_supported is not None
                            and t - primary.last_supported > role_config.role_continuity_hold_seconds
                            and t - teacher_intelligence.support_start(acquired.track_id)
                            >= role_config.confirmation_span_seconds
                            and any(ev.track_id == acquired.track_id and not ev.contradictory for ev in evidence)
                        ):
                            # Primary track has been unobserved beyond role_continuity_hold_seconds;
                            # perform a fresh, uninherited acquisition on the newly verified candidate.
                            primary.acquire(acquired.track_id, t)
                            _, presence_reason = primary.evaluate_current(
                                acquired, t, role_config, direct_threshold=self.role_confirmation_threshold)
                            selected, direct_support = acquired, True
                            latest_role_decision["reason"] = presence_reason = "fresh_acquisition_after_track_loss"
                        elif (
                            getattr(self, "v3_reacquisition", True)
                            and track_aware
                            and acquired is None
                            and primary.last_supported is not None
                            and t - primary.last_supported > role_config.tracked_continuity_hold_seconds
                        ):
                            # Release dead primary association after prolonged loss so new candidates are not blocked.
                            primary.leave_view()
                            teacher_intelligence.reset_role()
                            latest_track = None
                            latest_role_decision.update(status="temporarily_uncertain", reason="primary_association_expired")
                        elif (historical is None and acquired is not None and primary.last_supported is not None
                              and acquired.first_seen >= primary.last_supported - 1.0
                              and acquired.track_id not in primary.seen_while_supported
                              and t - teacher_intelligence.support_start(acquired.track_id)
                              >= teacher_intelligence.config.confirmation_span_seconds
                              and any(ev.track_id == acquired.track_id and not ev.contradictory for ev in evidence)):
                            # This is a fresh role acquisition after loss. The
                            # successor receives no identity or role history.
                            primary.acquire(acquired.track_id, t)
                            if track_aware:
                                primary.evaluate_current(acquired, t, role_config,
                                                         direct_threshold=self.role_confirmation_threshold)
                            selected, direct_support = acquired, True
                            latest_role_decision["reason"] = "fresh_acquisition_after_track_loss"
                    if (track_aware and acquired is not None and historical is not None
                            and primary.allows_switch(acquired, decision, t, role_config,
                                                      direct_threshold=self.role_confirmation_threshold)):
                        primary.acquire(acquired.track_id, t)
                        _, presence_reason = primary.evaluate_current(
                            acquired, t, role_config, direct_threshold=self.role_confirmation_threshold)
                        selected, direct_support, gap_start = acquired, True, None
                        latest_role_decision["reason"] = presence_reason = "sustained_role_candidate_switch"
                    elif track_aware and acquired is None:
                        primary.allows_switch(None, decision, t, role_config,
                                              direct_threshold=self.role_confirmation_threshold)
                if selected is not None:
                    primary.seen_while_supported.update(
                        tr.track_id for tr in tracked if not tr.ambiguous and tr.track_id != selected.track_id
                    )
                latest_role_decision["track_id"] = selected.track_id if selected else None
                latest_role_decision["primary_state"] = primary.status
                if primary.track_id is not None:
                    latest_role_decision["status"] = (
                        "teacher_selected" if direct_support else "tracking_supported" if selected
                        else "temporarily_uncertain"
                    )
                    if selected is None or selected.track_id != decision.track_id:
                        latest_role_decision["heuristic_score"] = None
            if not self.contextual_role:
                selected = (
                    tracked[0]
                    if direct_count
                    and not tracked[0].ambiguous
                    and candidates[0].confidence >= self.role_confirmation_threshold
                    else None
                )
                direct_support = selected is not None
            if not persistent_primary and (evidence or direct_count) and selected is None:
                latest_track = None
            role_score = selected.observations[-1].teacher_confidence if direct_support and selected else None
            remember_packet(t, packet)

            # Only credit an interval after a later sample establishes elapsed time.
            if pending is not None:
                start, state = pending
                native = self.metadata.get("source_fps")
                tolerance = min(.05, 1 / native) if native else 0.0
                covered = coverage_end(start, t, period, timestamp_tolerance=tolerance)
                lecture.add(start, t if t - covered < 1e-8 else covered, state)
                if covered + 1e-8 < t:
                    lecture.add(covered, t, State.NO_DATA)
                    outside_track = None
                    empty_streak_start = empty_streak_packet = None
                    empty_streak_samples = 0
                    negative_evidence_confirmed = False
                last_end = t
            detected = direct_support
            if selected is not None:
                empty_streak_start = None
                empty_streak_samples = 0
                empty_streak_packet = None
                negative_evidence_confirmed = False
                support_start = (
                    teacher_intelligence.support_start(selected.track_id)
                    if self.contextual_role
                    else selected.first_seen
                )
                if (
                    geometry
                    and geometry.entrance_exit_line
                    and selected.transition == "fragment"
                    and latest_track != selected.track_id
                    and role_confirmed_at is not None
                    and support_start == selected.first_seen
                ):
                    self._credit_fragment_samples(lecture, selected, shape, period)
                latest_track = selected.track_id
                if selected.track_id == exit_track:
                    exit_verified_at = t
                if role_confirmed_at is None:
                    role_confirmed_at = t
                    first_observation = next((
                        obs.timestamp
                        for obs in selected.observations
                        if obs.confidence > 0
                        and obs.timestamp >= support_start
                        and obs.timestamp > last_disputed.get(selected.track_id, -1)
                    ), t)
                    self.event_refs[first_observation] = f"{self.id}:first-role"
                    self.ledger.event(
                        self.id,
                        "first-role",
                        "role_confirmed",
                        first_observation,
                        t,
                        f"frame:{packet.identifier}",
                        self.metadata,
                    )
                if exit_confirmed_without_doorway:
                    return_obs = next(
                        (
                            obs.timestamp
                            for obs in selected.observations
                            if obs.confidence > 0
                            and obs.timestamp >= support_start
                            and obs.timestamp > last_disputed.get(selected.track_id, -1)
                        ),
                        t,
                    )
                    lecture.confirm_return(return_obs, t)
                    exit_confirmed_without_doorway = False
                    event_this_frame = True
                for direction, event_at in crossings.pop(selected.track_id, []):
                    if event_at < support_start or t - event_at > teacher_intelligence.window_seconds:
                        continue
                    event_this_frame = True
                    self.ledger.event(
                        self.id,
                        f"{selected.track_id}:{direction}:{event_at}",
                        direction,
                        event_at,
                        t,
                        f"frame:{packet.identifier}",
                        dict(self.metadata, track_id=selected.track_id, parent_track_id=selected.parent_id),
                    )
                    self.event_refs[event_at] = f"{self.id}:{selected.track_id}:{direction}:{event_at}"
                    if direction == "entry":
                        if doorway_entry is None:
                            doorway_entry = event_at
                        if lecture.first_seen is None or event_at < lecture.first_seen:
                            arrival_basis = "doorway_entry"
                        lecture.confirm_arrival(event_at, t)
                        recent_link = (
                            self.contextual_role
                            and selected.handoff_velocity is None
                            and selected.parent_id is not None
                            and selected.parent_id == exit_track
                            and t - selected.first_seen <= teacher_intelligence.window_seconds
                            and support_start == selected.first_seen
                        )
                        if selected.track_id == exit_track or recent_link:
                            lecture.confirm_return(event_at, t)
                            if recent_link:
                                recovered_returns[event_at] = dict(
                                    method="motion_supported_fragment",
                                    parent_track_id=exit_track,
                                    track_id=selected.track_id,
                                    confirmed_at=t,
                                )
                            exit_track = None
                        outside_track = None
                    else:
                        lecture.confirm_exit(event_at, t)
                        exit_track = selected.track_id
                        exit_verified_at = t
                        outside_track = selected.track_id
                        if persistent_primary:
                            primary.depart()
                # Observed classroom presence attributes arrival within attendance_deadline
                # without inventing timestamps when doorway calibration is absent or unseen (F06).
                if lecture.first_seen is None and direct_support and outside_track != selected.track_id:
                    for obs in selected.observations:
                        if (not obs.role_eligible or obs.timestamp < support_start
                                or obs.timestamp <= last_disputed.get(selected.track_id, -1)):
                            continue
                        if geometry and geometry.entrance_exit_line:
                            left, _, right, bottom = obs.box
                            foot = ((left + right) / (2 * width), bottom / height)
                            line = geometry.entrance_exit_line
                            if line.signed_side(foot) * (1 if line.positive_direction == "entry" else -1) <= 0:
                                continue
                        lecture.confirm_arrival(obs.timestamp, t)
                        arrival_basis = (
                            "observed_classroom_presence" if geometry and geometry.entrance_exit_line
                            else "observed_classroom_presence_no_doorway_calibration"
                        )
                        break
            # A prior exit establishes an event, not indefinite future absence.
            # Clear the outside association on any loss or conflicting interior sighting.
            state = State.UNKNOWN
            if selected is None:
                if not persistent_primary:
                    outside_track = None
            else:
                state = State.PRESENT if direct_support else State.INFERRED
                if geometry and geometry.entrance_exit_line and (outside_track == selected.track_id or exit_track is not None):
                    x1, _, x2, bottom = selected.observations[-1].box
                    foot = ((x1 + x2) / (2 * width), bottom / height)
                    line = geometry.entrance_exit_line
                    inside = line.signed_side(foot) * (1 if line.positive_direction == "entry" else -1)
                    if inside > 0 and not (persistent_primary and outside_track == selected.track_id):
                        outside_track = None
                    else:
                        state = State.ABSENT if inside < 0 and outside_track == selected.track_id else State.UNKNOWN
            if persistent_primary and outside_track is not None:
                primary.depart()
            if selected and selected.track_id in doors and doors[selected.track_id].pending is not None:
                state = State.UNKNOWN  # crossing observed, direction still awaiting dwell confirmation

            if (state in (State.PRESENT, State.INFERRED) and gap_start is not None
                    and _revise_trailing_unknown(lecture, gap_start, State.INFERRED)):
                lecture.revisions.append(dict(start=gap_start, end=t, state="inferred",
                                              basis="short_gap_continuity", confirmed_at=t))

            if self.metadata["scripted"] and getattr(frame, "reviewed_empty", False) and not tracked:
                state = State.ABSENT
                if empty_streak_start is None:
                    empty_streak_start = t
                    empty_streak_samples = 1
                    empty_streak_packet = packet
                else:
                    empty_streak_samples += 1
                negative_evidence_confirmed = True
            elif (
                selected is None
                and not self.metadata.get("edited_recording")
                and not current_primary_observed
                and outside_track is None
                and not self.fusion.raw_teacher_candidates
            ):
                if empty_streak_start is None:
                    empty_streak_start = t
                    empty_streak_samples = 1
                    empty_streak_packet = packet
                else:
                    empty_streak_samples += 1
                if (
                    empty_streak_start is not None
                    and empty_streak_samples >= self.negative_evidence_min_samples
                    and (t - empty_streak_start) >= self.negative_evidence_seconds
                ):
                    if _revise_trailing_unknown(lecture, empty_streak_start, State.ABSENT):
                        lecture.revisions.append(dict(start=empty_streak_start, end=t, state="absent",
                                                      basis="sustained_healthy_negative_evidence", confirmed_at=t))
                    state = State.ABSENT
                    negative_evidence_confirmed = True
                    if persistent_primary and primary.track_id is not None and primary.track_id not in tracker.tracks:
                        primary.depart(release=True)
                        teacher_intelligence.reset_role()
                        latest_track = None
                    if (
                        lecture.first_seen is not None
                        and not (geometry and geometry.entrance_exit_line)
                        and empty_streak_start < duration - self.policy.end_grace
                        and not any(x["return_at"] is None for x in lecture.exits)
                        and not any(x["at"] == empty_streak_start for x in lecture.exits)
                    ):
                        lecture.confirm_exit(empty_streak_start, t)
                        exit_confirmed_without_doorway = True
                        event_this_frame = True
                        if empty_streak_packet is not None:
                            remember_packet(empty_streak_start, empty_streak_packet)
                        self.event_refs[empty_streak_start] = f"{self.id}:negative-exit:{empty_streak_start}"
                        self.ledger.event(
                            self.id,
                            f"negative-exit:{empty_streak_start}",
                            "exit",
                            empty_streak_start,
                            t,
                            f"frame:{packet.identifier}",
                            dict(self.metadata, basis="sustained_negative_evidence_no_doorway"),
                        )
            elif selected is None and (self.fusion.raw_teacher_candidates or current_primary_observed):
                empty_streak_start = None
                empty_streak_samples = 0
                empty_streak_packet = None
                negative_evidence_confirmed = False

            pending = (t, state)
            last_role_score = role_score
            last_role_detected = detected
            shape = getattr(frame, "shape", None)
            last_frame_size = (int(shape[1]), int(shape[0])) if shape is not None and len(shape) >= 2 else (None, None)
            last_pts_seconds = packet.source_pts_seconds if packet.source_pts_seconds is not None else t
            frame_dets = []
            for tr, cand in zip(tracked[:direct_count], tracking_fused, strict=True):
                if (cand.role_eligible or tr is selected
                        or (persistent_primary and current_primary_observed and tr.track_id == primary.track_id)):
                    obs = tr.observations[-1]
                    frame_dets.append({
                        "box_xyxy": [round(float(v), 2) for v in cand.teacher.box],
                        "person_box": list(obs.person_box or obs.box),
                        "teacher_box": list(cand.teacher.box),
                        "primary_teacher": selected is tr,
                        "person_confidence": obs.person_confidence,
                        "teacher_confidence": obs.teacher_confidence,
                        "tracking_association_score": obs.association_score,
                        "confidence": round(float(obs.confidence), 6),
                        "confidence_percent": round(float(obs.confidence) * 100.0, 1),
                        "confidence_color": _confidence_band(obs.confidence),
                        "track_id": tr.track_id,
                        "role_confirmed": bool(detected and tr.track_id == latest_track),
                    })
            for person, track in zip(people, tracked[direct_count:], strict=True):
                frame_dets.append(dict(
                    box_xyxy=list(person.box), confidence=float(person.confidence), track_id=track.track_id,
                    person_box=list(person.box), person_confidence=person.confidence, teacher_confidence=None,
                    tracking_association_score=track.observations[-1].association_score,
                    primary_teacher=selected is track, role_confirmed=False, kind="other_person",
                ))
            last_detections = frame_dets
            det_record = {
                "seq": detection_seq,
                "source_frame_index": packet.identifier,
                "elapsed": t,
                "source_video_seconds": last_pts_seconds,
                "teacher_present": "YES" if raw_detected else "NO",
                "confidence": round(float(raw_score), 6) if raw_score is not None else None,
                "confidence_percent": round(float(raw_score) * 100.0, 1) if raw_score is not None else None,
                "confidence_color": _confidence_band(raw_score),
                "candidate_count": len(frame_dets),
                "detections": frame_dets,
                "frame_width": last_frame_size[0],
                "frame_height": last_frame_size[1],
                "role_confirmed": bool(detected),
                "primary_teacher_track_id": selected.track_id if selected else None,
                "primary_teacher_state": primary.status if persistent_primary else None,
                "primary_person_observed": direct_support or current_primary_observed,
                "presence_basis": "teacher_model" if direct_support else "physical_tracking" if selected else None,
                "primary_teacher_model_confidence": selected.observations[-1].teacher_confidence if selected else None,
                "observation_state": state.value,
                "camera_health": "healthy",
            }
            current = selected.track_id if selected else (
                primary.track_id if persistent_primary and current_primary_observed else None
            )
            current_detection = next((d for d in frame_dets if d["track_id"] == current), None)
            bind_observation(det_record, track_id=primary.track_id if persistent_primary else current,
                             primary=current_detection, established=bool(primary.track_id if persistent_primary else current),
                             period=period, skipped_frames=packet.skipped_frames,
                             raw_box=list(raw_box) if raw_box is not None else None,
                             support_reason=presence_reason, role_evidence=primary.role_evidence)
            if self.on_frame is not None:
                if self.metadata.get("diagnose_presence"):
                    observed_track = tracker.tracks.get(current or primary.track_id or "")
                    det_record["continuity_diagnostic"] = {
                        "track_age_seconds": t - observed_track.first_seen if observed_track else None,
                        "seconds_since_current_observation": t - observed_track.last_seen if observed_track else None,
                        "track_transition": observed_track.transition if observed_track else None,
                        "compatible_association": bool(current_detection and
                                                       current_detection.get("tracking_association_score") is not None),
                        "competing_candidates": decision.ranked_candidates[:3],
                        "direct_eligible": state == State.PRESENT and direct_support,
                        "tracking_eligible": state == State.INFERRED,
                    }
                self.on_frame(packet, det_record, duration)
            detection_seq += 1
            recent_frames.append(det_record)
            detection_batch.append(det_record)
            if len(detection_batch) >= 25:
                flush_detections()
            current_band = _confidence_band(raw_score)
            now = monotonic()
            if (
                now - last_flush >= .25
                or detected != previous_detected
                or state != previous_state
                or raw_detected != previous_raw_detected
                or current_band != previous_confidence_band
                or crossed_deadline
                or event_this_frame
            ):
                publish(
                    t,
                    role_score,
                    detected,
                    sampled=True,
                    raw_detected=raw_detected,
                    raw_score=raw_score,
                    raw_box=raw_box,
                    sub_threshold=sub_threshold,
                    detections=frame_dets,
                    frame_size=last_frame_size,
                    source_video_seconds=last_pts_seconds,
                )
                last_flush = now
            previous_detected, previous_state = detected, state
            previous_raw_detected, previous_confidence_band = raw_detected, current_band

        if self.cancel.is_set():
            self.phase = Phase.CANCELLED
            publish(max(previous, 0), None, None, sampled=False)
            return
        if pending:
            start, state = pending
            end = min(duration, start + period, self.source_end if self.source_end is not None else previous + frame_period)
            if end > start:
                if (
                    negative_evidence_confirmed
                    and state == State.ABSENT
                    and empty_streak_start is not None
                ):
                    _revise_trailing_unknown(lecture, empty_streak_start, State.ABSENT)
                lecture.add(start, end, state)
                last_end = end
        if last_end < duration:
            lecture.add(last_end, duration, State.NO_DATA)
        if self.defer_completion:
            self.phase = Phase.FINALIZING
            self.metadata["report_ready"] = False
            self.metadata["report_status"] = "generating"
            self.metadata["analysis_complete"] = True
            self.metadata["expected_observation_count"] = detection_seq
            self.metadata.setdefault("annotated_mp4_ready", False)
            self.metadata.setdefault("annotated_mp4_status", "not_started")
        else:
            self.phase = Phase.COMPLETED
        tail_sampled = last_end == duration and previous >= 0
        publish(
            duration,
            last_role_score if tail_sampled else None,
            last_role_detected if tail_sampled else None,
            sampled=tail_sampled,
            raw_detected=last_raw_detected if tail_sampled else None,
            raw_score=last_raw_score if tail_sampled else None,
            raw_box=last_raw_box if tail_sampled else None,
            sub_threshold=last_sub_threshold if tail_sampled else 0,
            detections=last_detections if tail_sampled else None,
            frame_size=last_frame_size if tail_sampled else (None, None),
            source_video_seconds=last_pts_seconds if tail_sampled else None,
        )

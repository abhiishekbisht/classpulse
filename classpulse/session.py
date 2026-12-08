"""Shared recorded and scripted frame-to-report session."""
import json
import math
import uuid
from enum import Enum
from pathlib import Path
from collections import deque
from threading import Event
from time import monotonic, perf_counter
from tempfile import NamedTemporaryFile
from .calibration import DoorwayObserver
from .detectors import Frame
from .ledger import Ledger
from .reporting import ReportService
from .policy import Lecture, Policy, State
from .tracking import AnonymousTrack, Detection, MIN_ROLE_CONFIDENCE, TrackManager, TrackingConfig
from .intelligence import CandidateEvidence, TeacherIntelligence, RoleIntelligenceConfig
from .spatial import SpatialContext
from .behavior import extract_behavioral_features

class Phase(str, Enum):
    CREATED = "CREATED"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Session:
    def __init__(self, runtime: Path, duration: float, period: float, fusion, *,
                 geometry=None, room="Unspecified", model="scripted", version="1",
                 checksum=None, threshold=None, scripted=False, preliminary=False,
                 tracking=True, contextual_role=True, on_publish=None,
                 role_confirmation_threshold: float = MIN_ROLE_CONFIDENCE,
                 tracking_association_iou: float = .35,
                 tracking_config: TrackingConfig | None = None,
                 role_intelligence_config: RoleIntelligenceConfig | None = None,
                 role_profile_id: str | None = None, camera_id: str | None = None,
                 calibration_status: str | None = None, calibration_id: str | None = None,
                 behavioral_diagnostics: bool = False):
        self.policy = Policy(duration=duration, grace=min(300,duration),
                             attendance_deadline=min(900,duration), end_grace=min(300,duration))
        if not math.isfinite(period) or period <= 0:
            raise ValueError("Invalid sampling period")
        if not math.isfinite(role_confirmation_threshold) or not 0 <= role_confirmation_threshold <= 1:
            raise ValueError("Invalid role confirmation threshold")
        if not math.isfinite(tracking_association_iou) or not 0 <= tracking_association_iou <= 1:
            raise ValueError("Invalid tracking association threshold")
        self.tracking, self.contextual_role = tracking, contextual_role
        self.role_confirmation_threshold = role_confirmation_threshold
        self.tracking_association_iou = tracking_association_iou
        self.tracking_config = tracking_config or TrackingConfig(
            association_iou=tracking_association_iou,
            high_confidence_threshold=max(.10, role_confirmation_threshold))
        self.role_intelligence_config = role_intelligence_config
        self.on_publish = on_publish
        self.source_end = None
        calibration_reason = calibration_status
        requested_calibration_id = calibration_id or getattr(geometry,"calibration_id",None)
        if geometry is not None:
            usable, reason = geometry.usable(camera_id=camera_id)
            if not usable:
                geometry = None
                calibration_reason = reason
        self.period, self.fusion, self.geometry = period, fusion, geometry
        self.camera_id = camera_id
        self.behavioral_diagnostics = bool(behavioral_diagnostics)
        self.spatial_mode = bool(role_intelligence_config and role_intelligence_config.mode == "temporal_spatial")
        self.spatial_context = (SpatialContext(geometry,camera_id=camera_id,
                               max_history=(role_intelligence_config.history_capacity if role_intelligence_config else 256),
                               max_gap_seconds=(role_intelligence_config.freshness_seconds if role_intelligence_config else 2.0))
                                if self.spatial_mode or self.behavioral_diagnostics else None)
        self.spatial_status = (self.spatial_context.reason if self.spatial_context else
                               calibration_status or ("calibration_available_profile_disabled" if geometry else "calibration_unavailable"))
        self.calibration_status = calibration_reason or self.spatial_status
        self.runtime = runtime
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.id = str(uuid.uuid4())
        self.phase = Phase.CREATED
        self.cancel = Event()
        self.metadata = dict(session_id=self.id,room=room,model=model,model_version=version,
                             model_sha256=checksum,threshold=threshold,teacher="Unassigned",
                             role_confirmation_threshold=role_confirmation_threshold,
                             role_profile=role_profile_id or (role_intelligence_config.mode
                                                              if role_intelligence_config else "baseline"),
                             spatial_profile=self.spatial_mode, camera_id=camera_id,
                             behavioral_diagnostics=self.behavioral_diagnostics,
                             calibration_id=requested_calibration_id,
                             calibration_status=self.calibration_status,
                             schedule="Relative to scheduled start",scripted=scripted,
                             lecture_id=self.id,classroom_id=room,subject="Unspecified subject",
                             source_id=None,source_mode="synthetic_demo" if scripted else "recorded_neural",
                             monitoring_mode="synthetic_demo" if scripted else "recorded_neural",
                             mode="DEMO MODE — SCRIPTED OBSERVATIONS" if scripted else "REAL MODEL MODE — ACTUAL INFERENCE")
        self.reports = ReportService(self.id, preliminary_minutes=10 if preliminary else None)
        self.ledger = Ledger(runtime/"reports.sqlite3")
        self.snapshot = {}
        self.error = None
        self.event_refs = {}
        self.phase = Phase.READY

    def run(self, frames, *, frame_period=None):
        if self.phase != Phase.READY:
            raise ValueError("Session has already started")
        self.phase = Phase.RUNNING
        try:
            self._process(frames, frame_period or self.period)
        except Exception as exc:
            self.phase = Phase.FAILED
            self.error = str(exc)
            self.write(dict(self.snapshot,error=self.error))
            raise
        finally:
            close = getattr(frames,"close",None)
            if close:
                close()
        return self.snapshot

    def write(self, value):
        self.snapshot = dict(value, **self.metadata, lifecycle=self.phase.value)
        with NamedTemporaryFile(mode="w",dir=self.runtime,delete=False) as tmp:
            json.dump(self.snapshot,tmp,allow_nan=False)
        Path(tmp.name).replace(self.runtime/"latest.json")
        if self.on_publish is not None:
            self.on_publish(self.snapshot)

    def _credit_fragment_samples(self, lecture: Lecture, track: AnonymousTrack, shape: tuple, period: float) -> None:
        """Reclassify a directly sampled interior run once this fragment earns its role."""
        if not lecture.intervals:
            return
        tail = lecture.intervals[-1]
        if (tail.state != State.UNKNOWN or tail.end != track.last_seen
                or not tail.start <= track.first_seen < tail.end):
            return
        line = self.geometry.entrance_exit_line
        if line is None:
            return
        sign = 1 if line.positive_direction == "entry" else -1
        previous = track.first_seen
        for obs in track.observations:
            x, _, r, bottom = obs.box
            foot = ((x+r)/(2*shape[1]), bottom/shape[0])
            inside = self.geometry.in_teaching_zone(foot) or self.geometry.in_seating_zone(foot)
            if (obs.confidence < MIN_ROLE_CONFIDENCE or obs.timestamp-previous > period+1e-8
                    or sign*line.signed_side(foot) <= 0 or not inside):
                return
            previous = obs.timestamp
        lecture.intervals.pop()
        if tail.start < track.first_seen:
            lecture.add(tail.start, track.first_seen, State.UNKNOWN)
        lecture.add(track.first_seen, tail.end, State.PRESENT)

    def _process(self, frames, frame_period):
        period, duration, geometry = self.period, self.policy.duration, self.geometry
        lecture = Lecture(self.policy)
        doors, crossings = {}, {}
        exit_track = None
        exit_verified_at = None
        last_disputed = {}
        recovered_returns = {}
        outside_track = first_observation = doorway_entry = role_confirmed_at = latest_track = None
        tracker = TrackManager(config=self.tracking_config)
        latest_spatial = {}
        latest_behavioral = {}
        spatial_overhead_ms = 0.0
        behavioral_overhead_ms = 0.0
        doorway_status = {}
        teacher_intelligence = TeacherIntelligence(
            window_seconds=self.tracking_config.source_observation_freshness_seconds,
            minimum_confidence=.43, ambiguity_margin=self.tracking_config.reassociation_ambiguity_margin,
            minimum_samples=self.tracking_config.confirmation_observations,
            history_capacity=self.tracking_config.max_track_history,
            config=self.role_intelligence_config)
        latest_role_decision = {"status": "unknown_no_candidate",
                                "reason": "insufficient_teacher_evidence",
                                "track_id": None, "heuristic_score": 0.0,
                                "candidates": {}}
        last_direct = None
        pending = last_score = None
        last_end = 0.
        previous = -1.
        last_flush = -1.
        persisted = []
        def publish(now,confidence,detected):
            result = lecture.snapshot(now)
            result.update(first_teacher_observation=first_observation,doorway_entry=doorway_entry,
                          role_confirmed_at=role_confirmed_at,track_id=latest_track if detected or (pending and pending[1]==State.INFERRED) else None,
                          observation_state=pending[1].value if detected is not None and pending else "no_data",
                          frame=dict(teacher_present="N/A" if detected is None else "YES" if detected else "UNCERTAIN",
                                     confidence=confidence))
            result["role_decision"] = latest_role_decision
            result["spatial_evidence"] = dict(status=self.spatial_status,
                profile_enabled=self.spatial_mode, camera_id=self.camera_id,
                calibration_id=self.metadata.get("calibration_id"),
                latest=latest_spatial, processing_overhead_ms=spatial_overhead_ms,
                doorway_by_track=doorway_status)
            result["behavioral_evidence"] = dict(enabled=self.behavioral_diagnostics,
                role_fusion=False, reason=("diagnostic_only_no_role_discrimination_established"
                    if self.behavioral_diagnostics else "disabled"),
                by_track=latest_behavioral, processing_overhead_ms=behavioral_overhead_ms)
            active = tracker.tracks.get(result["track_id"])
            result["frame"]["bounding_box_xyxy"] = (list(active.observations[-1].box)
                if detected is True and active and active.observations else None)
            result["track_lineage"] = (dict(session_id=self.id, track_id=active.track_id,
                                            parent_track_id=active.parent_id, transition=active.transition)
                                       if active else None)
            if hasattr(self.fusion, "metrics_snapshot"):
                result["performance"] = self.fusion.metrics_snapshot()
            result["reports"] = [dict(r.report,evidence_event=self.event_refs.get(r.report["event_at"]))
                                 for r in self.reports.refresh(lecture,now)]
            for report in result["reports"]:
                if report.get("return_at") in recovered_returns:
                    report["return_attribution"] = recovered_returns[report["return_at"]]
            if self.phase == Phase.COMPLETED:
                result["reports"].append(dict(type="Final lecture summary",status=result["criterion"],
                    event_at=now,confirmed_at=now,generated_at=now,totals=result["totals"],
                    duration=duration, presence_ratio=result["presence_ratio"],
                    start_status=result["start_status"], end_status=result["end_status"]))
            nonlocal persisted
            if result["reports"] != persisted:
                self.ledger.sync(self.id,result["reports"],
                                 lecture_id=self.metadata.get("lecture_id",self.id),
                                 source_mode=self.metadata.get("source_mode","unknown"))
                persisted = [dict(row) for row in result["reports"]]
            self.write(result)

        previous_detected = previous_state = None
        publish(0,None,None)
        for packet in frames:
            if self.cancel.is_set():
                break
            period = self.period
            t, frame = packet.timestamp, packet.image
            if t <= previous:
                raise ValueError("Sample timestamps must strictly increase")
            if t >= duration:
                break
            if previous >= 0 and t-previous > self.tracking_config.interruption_gap_seconds:
                doors.clear()
                crossings.clear()
                for old_track_id in list(tracker.tracks):
                    if self.spatial_context: self.spatial_context.invalidate(old_track_id)
                latest_spatial.clear()
                latest_behavioral.clear()
                doorway_status.clear()
                tracker.tracks.clear()
                teacher_intelligence.reset_role()
                exit_track = latest_track = last_direct = None
                outside_track = None
            deadlines = (self.policy.attendance_deadline, self.reports.preliminary_seconds)
            crossed_deadline = any(d is not None and previous < d <= t for d in deadlines)
            previous = t
            if pending is None and t > 0:
                lecture.add(0,t,State.NO_DATA)
            event_this_frame = False
            fused = self.fusion.predict(packet)
            candidates = [Detection(t, row.teacher.box, row.teacher.confidence, row.teacher.track_id,
                                    ambiguous=row.ambiguous, role_eligible=row.role_eligible)
                          for row in fused]
            direct_count = len(candidates)
            candidates.extend(Detection(t, p.box, 0., p.track_id, role="person")
                              for p in self.fusion.unmatched_people)
            prior_ids = set(tracker.tracks)
            if not self.tracking:
                tracker.tracks.clear()
            tracking_started = perf_counter()
            tracked = tracker.update(candidates, timestamp=t)
            tracking_ms = (perf_counter() - tracking_started) * 1000
            performance = getattr(getattr(self.fusion, "performance", None), "add_tracking", None)
            if performance:
                active_count = len(tracker.tracks)
                lost_count = sum(track.last_seen < t for track in tracker.tracks.values())
                history_count = sum(len(track.observations) for track in tracker.tracks.values())
                performance(tracking_ms, active_count=active_count, lost_count=lost_count,
                            history_count=history_count)
            for retired_id in prior_ids - tracker.tracks.keys():
                teacher_intelligence.invalidate(retired_id)
                if self.spatial_context: self.spatial_context.invalidate(retired_id)
                latest_behavioral.pop(retired_id,None)
                latest_spatial.pop(retired_id,None)
                doorway_status.pop(retired_id,None)
                if retired_id == latest_track:
                    latest_track = last_direct = None
            if exit_track is not None and t-exit_verified_at > teacher_intelligence.window_seconds:
                exit_track = None
            # Fragment links require an unopposed trajectory throughout the handoff.
            if len(tracked) > 1:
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
            for track, candidate in zip(tracked[:direct_count], fused, strict=True):
                observation = track.observations[-1]
                left, top, right, bottom = observation.box
                height, width = frame.shape[:2]
                foot = ((left + right) / (2 * width), bottom / height)
                in_zone = bool(geometry and geometry.in_teaching_zone(foot))
                spatial = None
                if self.spatial_context:
                    spatial_started=perf_counter()
                    spatial=self.spatial_context.observe(track.track_id,t,observation.box,width,height)
                    spatial_overhead_ms += (perf_counter()-spatial_started)*1000
                    latest_spatial[track.track_id] = dict(reason=spatial.reason, available=spatial.available,
                        point=spatial.point, zones=list(spatial.zone_membership),
                        time_in_zones=spatial.time_in_zones, transitions=spatial.transitions,
                        teaching_area_image_distance=spatial.distance_to_teaching_area_image,
                        student_area_image_distance=spatial.distance_to_student_area_image,
                        entry_exit_proximity_image=spatial.entry_exit_proximity_image,
                        student_area=spatial.student_area, occlusion_fraction=spatial.occlusion_fraction,
                        freshness_seconds=spatial.freshness_seconds, reliability=spatial.reliability)
                behavioral=None
                if self.behavioral_diagnostics:
                    continuity_reliable=(not track.ambiguous and not (track.first_seen==t and track.transition in
                        {"fragment","provisional_reset","discontinuity"}))
                    behavior_started=perf_counter()
                    behavioral=extract_behavioral_features(track.observations,width=width,height=height,
                        timestamp=t,max_gap_seconds=self.tracking_config.interruption_gap_seconds,
                        max_observations=self.tracking_config.max_track_history,
                        continuity_reliable=continuity_reliable,
                        occlusion_fraction=spatial.occlusion_fraction if spatial and spatial.available else 0.0)
                    behavior_ms=(perf_counter()-behavior_started)*1000
                    behavioral_overhead_ms+=behavior_ms
                    latest_behavioral[track.track_id]=behavioral.to_dict()
                    recorder=getattr(getattr(self.fusion,"performance",None),"add_behavior",None)
                    if recorder: recorder(behavior_ms,history_count=behavioral.observation_count)
                if geometry and geometry.entrance_exit_line and observation.confidence >= MIN_ROLE_CONFIDENCE and not track.ambiguous:
                    if track.track_id not in doors:
                        doors[track.track_id] = DoorwayObserver(geometry.entrance_exit_line,
                            doorway_region=geometry.entry_exit_doorway)
                    reset_fragment = (track.first_seen == t and track.transition in
                                      {"fragment","discontinuity","provisional_reset"})
                    event = doors[track.track_id].update(t, foot, continuity_reliable=not reset_fragment)
                    doorway_status[track.track_id] = doors[track.track_id].state
                    if event: crossings.setdefault(track.track_id, deque(maxlen=8)).append(event)
                if self.role_intelligence_config and self.role_intelligence_config.mode in {"temporal","temporal_spatial"}:
                    reliable_continuity = not (track.first_seen == t and track.transition in
                                               {"fragment", "provisional_reset", "discontinuity"})
                    valid_role_candidate = (candidate.role_eligible and not track.ambiguous
                        and observation.confidence >= self.tracking_config.high_confidence_threshold
                        and observation.confidence >= self.role_confirmation_threshold)
                    zones=set(spatial.zone_membership) if spatial and spatial.available else set()
                    spatial_hint=0.0
                    if "teaching_zone" in zones or "teacher_desk" in zones: spatial_hint=.5
                    if any(z.startswith("movement_corridor_") for z in zones): spatial_hint=max(spatial_hint,.25)
                    presenter_ambiguity=bool(spatial and spatial.student_area and "teaching_zone" in zones)
                    evidence.append(CandidateEvidence(
                        track.track_id, t, observation.confidence,
                        teaching_zone=in_zone, role_hint=1,
                        continuity_reliable=reliable_continuity and not track.ambiguous,
                        spatial_reliability=spatial.reliability if spatial and spatial.available else 1.0,
                        spatial_hint=0.0 if presenter_ambiguity else spatial_hint,
                        contradictory=not valid_role_candidate,
                        competing=track.ambiguous))
                    if not valid_role_candidate:
                        continue
                elif (track.ambiguous or not candidate.role_eligible
                        or observation.confidence < self.tracking_config.high_confidence_threshold
                        or observation.confidence < self.role_confirmation_threshold):
                    continue
                if not (self.role_intelligence_config and self.role_intelligence_config.mode in {"temporal","temporal_spatial"}):
                    evidence.append(CandidateEvidence(track.track_id, t, observation.confidence,
                                                      teaching_zone=in_zone, role_hint=1))
                if observation.confidence < MIN_ROLE_CONFIDENCE:
                    doors.pop(track.track_id, None)
                    crossings.pop(track.track_id, None)
                    track.parent_id = None
                    if exit_track == track.track_id:
                        exit_track = None
                    continue
            for expired in doors.keys() - tracker.tracks.keys():
                del doors[expired]
                crossings.pop(expired, None)
                doorway_status.pop(expired,None)
            if self.spatial_context:
                for spatial_track, details in list(latest_spatial.items()):
                    age=self.spatial_context.freshness(spatial_track,t)
                    details["freshness_seconds"]=age
                    if details.get("available") and (age is None or age > self.spatial_context.max_gap_seconds):
                        details["reason"]="spatial_evidence_stale"
            if self.behavioral_diagnostics:
                for behavior in latest_behavioral.values():
                    last_seen=behavior.get("last_observation_timestamp")
                    age=max(0.0,t-last_seen) if last_seen is not None else None
                    behavior["freshness_seconds"]=age
                    if age is None or age>self.tracking_config.interruption_gap_seconds:
                        behavior["available"]=False
                        behavior["reason"]="behavior_evidence_stale"
            role_started=perf_counter()
            decision=teacher_intelligence.update(t,evidence)
            role_elapsed=(perf_counter()-role_started)*1000
            role_recorder=getattr(getattr(self.fusion,"performance",None),"add_role",None)
            if role_recorder: role_recorder(role_elapsed)
            latest_role_decision = {
                "status": decision.status, "reason": decision.reason,
                "track_id": decision.track_id, "heuristic_score": decision.confidence,
                "candidates": decision.evidence or {
                    track_id: {"heuristic_role_score": score}
                    for track_id, score in decision.candidate_scores.items()},
            }
            if decision.status == "unknown_competing_candidates" and self.contextual_role:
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
            selected = next((track for track in tracked if track.track_id == decision.track_id), None)
            if not self.contextual_role:
                selected = (tracked[0] if direct_count and not tracked[0].ambiguous
                            and candidates[0].confidence >= self.role_confirmation_threshold else None)
            if (evidence or direct_count) and selected is None:
                # Competing or weak direct evidence breaks role continuity.
                last_direct = None
                latest_track = None
            score = selected.observations[-1].confidence if selected else None
            last_score=score
            # Only credit an interval after a later sample establishes elapsed time.
            if pending is not None:
                start,state=pending
                covered = min(t, start + period)
                lecture.add(start, t if t-covered < 1e-8 else covered, state)
                if covered + 1e-8 < t:
                    lecture.add(covered, t, State.NO_DATA)
                    outside_track = None
                last_end=t
            detected=selected is not None
            if detected:
                support_start = (teacher_intelligence.support_start(selected.track_id)
                                 if self.contextual_role else selected.first_seen)
                if (geometry and geometry.entrance_exit_line and selected.transition == "fragment" and latest_track != selected.track_id
                        and role_confirmed_at is not None and support_start == selected.first_seen):
                    self._credit_fragment_samples(lecture, selected, frame.shape, period)
                latest_track = selected.track_id
                last_direct = t
                if selected.track_id == exit_track:
                    exit_verified_at = t
                if role_confirmed_at is None:
                    role_confirmed_at = t
                    first_observation = next(obs.timestamp for obs in selected.observations if obs.confidence > 0 and obs.timestamp >= support_start and obs.timestamp > last_disputed.get(selected.track_id, -1))
                    self.event_refs[first_observation] = f"{self.id}:first-role"
                    self.ledger.event(self.id,"first-role","role_confirmed",first_observation,t,
                                      f"frame:{packet.identifier}",self.metadata)
                for direction, event_at in crossings.pop(selected.track_id, []):
                    if event_at < support_start or t - event_at > teacher_intelligence.window_seconds:
                        continue
                    event_this_frame = True
                    self.ledger.event(self.id, f"{selected.track_id}:{direction}:{event_at}", direction,
                                      event_at,t,f"frame:{packet.identifier}",
                                      dict(self.metadata, track_id=selected.track_id, parent_track_id=selected.parent_id))
                    self.event_refs[event_at] = f"{self.id}:{selected.track_id}:{direction}:{event_at}"
                    if direction == 'entry':
                        if doorway_entry is None:
                            doorway_entry = event_at
                        lecture.confirm_arrival(event_at, t)
                        recent_link = (self.contextual_role and selected.handoff_velocity is None
                                       and selected.parent_id is not None and selected.parent_id == exit_track
                                       and t-selected.first_seen <= teacher_intelligence.window_seconds
                                       and support_start == selected.first_seen)
                        if selected.track_id == exit_track or recent_link:
                            lecture.confirm_return(event_at)
                            if recent_link:
                                recovered_returns[event_at] = dict(method="motion_supported_fragment",
                                    parent_track_id=exit_track, track_id=selected.track_id, confirmed_at=t)
                            exit_track = None
                        outside_track = None
                    else:
                        lecture.confirm_exit(event_at, t)
                        exit_track = selected.track_id
                        exit_verified_at = t
                        outside_track = selected.track_id
                # Presence observed within grace proves an on-time start even
                # when the teacher was already inside before recording began.
                if lecture.first_seen is None:
                    for obs in selected.observations:
                        if obs.confidence == 0 or obs.timestamp < support_start or obs.timestamp <= last_disputed.get(selected.track_id, -1):
                            continue
                        if obs.timestamp > lecture.policy.grace:
                            break
                        left, _, right, bottom = obs.box
                        foot = ((left+right)/(2*frame.shape[1]), bottom/frame.shape[0])
                        if geometry is None or geometry.in_teaching_zone(foot) or geometry.in_seating_zone(foot):
                            lecture.confirm_arrival(obs.timestamp, t)
                            break
            # A prior exit establishes an event, not indefinite future absence.
            # Clear the outside association on any loss or conflicting interior sighting.
            state = State.UNKNOWN
            if selected is None:
                if (not evidence and outside_track is None and last_direct is not None
                        and t-last_direct <= self.tracking_config.occlusion_tolerance_seconds
                        and any(track.track_id == latest_track for track in tracked[direct_count:])):
                    state = State.INFERRED
                outside_track = None
            else:
                state = State.PRESENT
                if geometry and geometry.entrance_exit_line and (outside_track == selected.track_id or exit_track is not None):
                    x1, _, x2, bottom = selected.observations[-1].box
                    foot = ((x1+x2)/(2*frame.shape[1]), bottom/frame.shape[0])
                    line = geometry.entrance_exit_line
                    inside = line.signed_side(foot) * (1 if line.positive_direction == "entry" else -1)
                    if inside > 0:
                        outside_track = None
                    else:
                        state = State.ABSENT if inside < 0 and outside_track == selected.track_id else State.UNKNOWN
            if selected and selected.track_id in doors and doors[selected.track_id].pending is not None:
                state = State.UNKNOWN  # crossing observed, direction still awaiting dwell confirmation
            if self.metadata["scripted"] and getattr(frame, "reviewed_empty", False) and not tracked:
                state = State.ABSENT
            pending = (t, state)
            now = monotonic()
            if now-last_flush >= .25 or detected != previous_detected or state != previous_state or crossed_deadline or event_this_frame:
                publish(t,score,detected)
                last_flush = now
            previous_detected, previous_state = detected, state
        if self.cancel.is_set():
            self.phase = Phase.CANCELLED
            publish(max(previous,0),None,None)
            return
        if pending:
            start,state = pending
            end = min(duration,start+period,self.source_end if self.source_end is not None else previous+frame_period)
            if end > start:
                lecture.add(start,end,state)
                last_end=end
        if last_end < duration:
            lecture.add(last_end,duration,State.NO_DATA)
        self.phase = Phase.COMPLETED
        publish(duration,last_score if last_end==duration else None,
                last_score is not None if last_end==duration else None)

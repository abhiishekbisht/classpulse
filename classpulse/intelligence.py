"""Contextual teacher candidate selection with explicit unknown states."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
from typing import Deque

from .presence import State
from .tracking import AnonymousTrack, MIN_ROLE_CONFIDENCE


@dataclass
class PrimaryTeacherAssociation:
    """Teacher role history independent of candidate rankings and backend IDs."""

    track_id: str | None = None
    last_direct: float | None = None
    last_supported: float | None = None
    status: str = "searching"
    seen_while_supported: set[str] = field(default_factory=set)
    role_evidence: float | None = None
    evidence_at: float | None = None
    contradictory_since: float | None = None
    gap_started_at: float | None = None
    recovered_gap_at: float | None = None
    challenger_id: str | None = None
    challenger_since: float | None = None
    last_person_observation: float | None = None

    def acquire(self, track_id: str, now: float) -> None:
        returning = self.status == "departed"
        self.track_id = track_id
        self.last_direct = self.last_supported = now
        self.status = "returned" if returning else "confirmed"
        self._clear_evidence()
        self.seen_while_supported.clear()

    def _clear_evidence(self) -> None:
        self.role_evidence = self.evidence_at = self.contradictory_since = None
        self.gap_started_at = self.recovered_gap_at = None
        self.challenger_id = self.challenger_since = None
        self.last_person_observation = None

    def allows_switch(self, challenger: AnonymousTrack | None, decision: TeacherDecision,
                      now: float, config: RoleIntelligenceConfig, *, direct_threshold: float) -> bool:
        """Require sustained superiority on one currently observed alternative."""
        if (challenger is None or challenger.track_id == self.track_id or challenger.ambiguous
                or self.track_id is None or self.last_direct == now
                or (self.role_evidence is not None and self.role_evidence >= config.minimum_confidence)
                or (challenger.observations[-1].teacher_confidence or 0.0) < direct_threshold
                or decision.confidence - decision.candidate_scores.get(self.track_id, 0.0) < config.switch_margin
                or decision.evidence.get(challenger.track_id, {}).get("positive_time_bins", 0)
                < config.switch_confirmation_observations):
            self.challenger_id = self.challenger_since = None
            return False
        if challenger.track_id != self.challenger_id or self.challenger_since is None:
            self.challenger_id, self.challenger_since = challenger.track_id, now
        return now - self.challenger_since >= config.confirmation_span_seconds

    def evaluate_current(
        self, track: AnonymousTrack, now: float, config: RoleIntelligenceConfig, *, direct_threshold: float,
    ) -> tuple[State, str]:
        """Validate an established role against a current, motion-associated observation."""
        obs = track.observations[-1]
        self.recovered_gap_at = None
        if (track.track_id != self.track_id or track.ambiguous or obs.timestamp != now
                or (track.first_seen == now and track.transition == "provisional_reset")):
            self.gap_started_at = None
            return State.UNKNOWN, "incompatible_physical_observation"

        score = obs.teacher_confidence
        direct = score is not None and score >= direct_threshold
        if obs.person_confidence is not None:
            self.last_person_observation = now
        recent_person = (self.last_person_observation is not None
                         and now - self.last_person_observation <= config.role_continuity_hold_seconds)
        # Either detector can supply current geometry. A weak teacher-only crop
        # needs recent independent person evidence before it can carry the role.
        physical = obs.association_score is not None and (
            obs.person_confidence is not None
            or (score is not None and (score >= config.retention_confidence_floor or recent_person)))
        state, reason = State.UNKNOWN, "insufficient_role_evidence"
        if direct or physical:
            since = 0.0 if self.evidence_at is None else max(0.0, now - self.evidence_at)
            if score is not None:
                weight = -math.expm1(-since / config.track_presence_smoothing_seconds)
                if self.role_evidence is None:
                    self.role_evidence = score
                else:
                    self.role_evidence += weight * (score - self.role_evidence)
                if score < config.retention_confidence_floor:
                    if self.contradictory_since is None:
                        self.contradictory_since = now
                else:
                    self.contradictory_since = None
            elif self.role_evidence is not None:
                # Missing model output ages the previous evidence without registering a negative score.
                self.role_evidence *= math.exp(-since / max(.01, config.tracked_continuity_hold_seconds))
                self.contradictory_since = None
            self.evidence_at = now
            if direct:
                state, reason = State.PRESENT, "current_teacher_evidence"
            elif self.role_evidence is not None and self.role_evidence >= config.retention_confidence_floor:
                state, reason = State.INFERRED, "observed_track_role_retained"
            elif (self.contradictory_since is not None
                  and now - self.contradictory_since >= config.track_presence_contradiction_seconds):
                self.leave_view()
                return State.UNKNOWN, "sustained_contradictory_role_evidence"
            elif physical and self.role_evidence is not None:
                reason = "accumulated_role_evidence_expired"
                if (self.last_supported is not None
                        and now - self.last_supported > config.role_continuity_hold_seconds):
                    self.leave_view()
                    return State.UNKNOWN, reason
        if state != State.UNKNOWN:
            if ((direct or physical) and track.transition in {"recovered", "continued", "steady"}
                    and self.gap_started_at is not None
                    and self.last_supported is not None
                    and now - self.last_supported <= config.track_presence_short_gap_seconds):
                self.recovered_gap_at = self.gap_started_at
            self.observe(now, direct=direct, recovered=track.transition == "recovered")
        self.gap_started_at = None
        return state, reason

    def observe(self, now: float, *, direct: bool, recovered: bool) -> None:
        if direct:
            self.last_direct = now
        self.last_supported = now
        if self.status == "departed":
            self.status = "returned"
        else:
            self.status = "recovering" if recovered else "tracking"

    def miss(self, now: float, tolerance: float, *, gap_eligible: bool = False) -> None:
        if self.status != "departed":
            self.status = ("occluded" if self.last_supported is not None
                           and now - self.last_supported <= tolerance else "uncertain")
        if gap_eligible and self.status == "occluded":
            if self.gap_started_at is None:
                self.gap_started_at = now
        else:
            self.gap_started_at = None

    def depart(self, *, release: bool = False) -> None:
        self.status = "departed"
        if release:
            self.track_id = None
            self.last_direct = self.last_supported = None
            self._clear_evidence()

    def leave_view(self) -> None:
        self.track_id = None
        self.last_direct = self.last_supported = None
        self.status = "uncertain"
        self._clear_evidence()
        self.seen_while_supported.clear()


@dataclass(frozen=True)
class CandidateEvidence:
    track_id: str
    timestamp: float
    detector_confidence: float
    teaching_zone: bool = False
    at_front_of_room: bool = False
    role_hint: float = 0.0
    continuity_reliable: bool = True
    spatial_reliability: float = 1.0
    spatial_hint: float = 0.0
    posture_hint: float = 0.0
    posture_label: str = "unknown"
    dwell_seconds: float = 0.0
    contradictory: bool = False
    competing: bool = False
    teacher_desk: bool = False
    board_area: bool = False
    lecture_context_hint: float = 0.0
    behavior_hint: float = 0.0
    previously_confirmed: bool = False
    seated_crowd_contrast: float = 0.0
    box_height_fraction: float | None = None

    def __post_init__(self) -> None:
        if (not self.track_id or not math.isfinite(self.timestamp) or self.timestamp < 0
                or any(not math.isfinite(v) or not 0 <= v <= 1 for v in
                       (self.detector_confidence, self.role_hint, self.spatial_reliability,
                        self.spatial_hint, self.posture_hint, self.lecture_context_hint,
                        self.behavior_hint, self.seated_crowd_contrast))
                or (self.box_height_fraction is not None and not 0.0 < self.box_height_fraction <= 1.0)):
            raise ValueError("candidate evidence values must be within [0, 1]")


@dataclass(frozen=True)
class TeacherDecision:
    timestamp: float
    track_id: str | None
    confidence: float
    status: str
    candidate_scores: dict[str, float]
    reason: str = "insufficient_teacher_evidence"
    evidence: dict[str, dict] = field(default_factory=dict)
    ranked_candidates: list[dict] = field(default_factory=list)
    operator_assisted: bool = False


@dataclass(frozen=True)
class RoleIntelligenceConfig:
    """Experimental temporal evidence settings; baseline mode preserves legacy decisions."""
    mode: str = "baseline"
    window_seconds: float = 8.0
    minimum_confidence: float = .43
    ambiguity_margin: float = .10
    continuity_bonus: float = .06
    confirmation_observations: int = 3
    evidence_bin_seconds: float = .5
    release_contradiction_bins: int = 2
    freshness_seconds: float = 2.0
    release_score: float = .35
    history_capacity: int = 256
    role_continuity_hold_seconds: float = 5.0
    continuity_decay_per_second: float = .06
    retention_confidence_floor: float = .22
    confirmation_span_seconds: float = .5
    person_association_bonus: float = .04
    switch_margin: float = .12
    switch_confirmation_observations: int = 3
    tracked_continuity_hold_seconds: float = 5.0
    perspective_ambiguity: bool = False
    track_presence_smoothing_seconds: float = 0.0
    track_presence_contradiction_seconds: float = 2.0
    track_presence_short_gap_seconds: float = 0.9
    track_presence_debounce_seconds: float = 0.0

    def __post_init__(self):
        if (self.mode not in {"baseline", "temporal", "temporal_spatial", "adaptive_v2", "adaptive_v3"}
                or not math.isfinite(self.window_seconds) or self.window_seconds <= 0
                or not math.isfinite(self.freshness_seconds) or self.freshness_seconds <= 0
                or not math.isfinite(self.evidence_bin_seconds) or self.evidence_bin_seconds <= 0
                or not 0 <= self.minimum_confidence <= 1
                or not 0 <= self.release_score <= self.minimum_confidence
                or not 0 <= self.ambiguity_margin <= 1
                or not 0 <= self.continuity_bonus <= 1
                or not 0 <= self.retention_confidence_floor <= 1
                or not math.isfinite(self.confirmation_span_seconds) or self.confirmation_span_seconds < 0
                or not 0 <= self.person_association_bonus <= 0.25
                or not 0 <= self.switch_margin <= 1
                or self.switch_confirmation_observations < 1
                or not math.isfinite(self.tracked_continuity_hold_seconds) or self.tracked_continuity_hold_seconds < 0
                or any(not math.isfinite(value) or value < 0 for value in (
                    self.track_presence_smoothing_seconds, self.track_presence_contradiction_seconds,
                    self.track_presence_short_gap_seconds))
                or not math.isfinite(self.role_continuity_hold_seconds) or self.role_continuity_hold_seconds < 0
                or not math.isfinite(self.continuity_decay_per_second) or self.continuity_decay_per_second < 0
                or self.confirmation_observations < 1 or self.release_contradiction_bins < 1
                or self.history_capacity < 1):
            raise ValueError("invalid role intelligence configuration")


@dataclass(frozen=True)
class _TemporalObservation:
    timestamp: float
    bucket: int
    score: float
    raw_confidence: float
    contradictory: bool
    competing: bool = False
    continuity_reliable: bool = True
    spatial_reliability: float = 1.0
    box_height_fraction: float | None = None


class TeacherIntelligence:
    """Aggregate recent candidate evidence, resolve competition, and retain role continuity."""
    def __init__(self, *, window_seconds: float = 12.0, minimum_confidence: float = 0.62,
                 ambiguity_margin: float = 0.12, continuity_bonus: float = 0.06, minimum_samples: int = 3,
                 history_capacity: int = 256, config: RoleIntelligenceConfig | None = None) -> None:
        if (minimum_samples < 1 or history_capacity < 1 or window_seconds <= 0
                or not 0 <= minimum_confidence <= 1 or not 0 <= ambiguity_margin <= 1
                or not 0 <= continuity_bonus <= 1):
            raise ValueError("invalid intelligence configuration")
        self.config = config or RoleIntelligenceConfig(
            mode="baseline", window_seconds=window_seconds, minimum_confidence=minimum_confidence,
            ambiguity_margin=ambiguity_margin, continuity_bonus=continuity_bonus,
            confirmation_observations=minimum_samples, history_capacity=history_capacity,
            release_score=min(.35, minimum_confidence))
        self.minimum_samples = self.config.confirmation_observations
        self.history_capacity = self.config.history_capacity
        self.window_seconds = self.config.window_seconds
        self.minimum_confidence = self.config.minimum_confidence
        self.ambiguity_margin = self.config.ambiguity_margin
        self.continuity_bonus = self.config.continuity_bonus
        self._history: dict[str, Deque[tuple[float, float]]] = {}
        self._temporal: dict[str, Deque[_TemporalObservation]] = {}
        self._origins: dict[str, float] = {}
        self._last_observation: dict[str, float] = {}
        self._contradictions: dict[str, int] = {}
        self._current: str | None = None
        self._last_confirmed_ts: float | None = None
        self._last_confirmed_score: float = 0.0
        self._operator_track: str | None = None

    def confirm_operator_track(self, track_id: str, timestamp: float) -> None:
        """Record explicit operator-assisted track selection (kept separate from auto eval)."""
        self._operator_track = track_id
        self._current = track_id
        self._last_confirmed_ts = float(timestamp)
        self._last_confirmed_score = max(self._last_confirmed_score, self.config.minimum_confidence)

    def clear_operator_track(self) -> None:
        self._operator_track = None

    @staticmethod
    def _score(e: CandidateEvidence) -> float:
        # Context raises confidence but cannot make a very weak detection definitive.
        contextual = (0.16 * float(e.teaching_zone) + 0.10 * float(e.at_front_of_room)
                      + 0.12 * e.role_hint + 0.05 * e.posture_hint)
        return min(1.0, 0.72 * e.detector_confidence + contextual)

    @staticmethod
    def _score_v2(e: CandidateEvidence) -> float:
        # Heuristic fusion across neural, person, zone, desk/board, posture/behavior, and lecture context.
        # Avoids double-counting zone signals: teaching_zone/desk/board share a capped spatial envelope.
        zone_cue = max(
            0.14 * float(e.teaching_zone),
            0.12 * float(e.teacher_desk),
            0.12 * float(e.board_area),
        ) + 0.04 * float(e.at_front_of_room)
        contextual = (
            min(0.14, zone_cue)
            + 0.10 * e.role_hint
            + 0.04 * e.posture_hint
            + 0.04 * e.behavior_hint
            + 0.04 * e.lecture_context_hint
            + 0.05 * e.seated_crowd_contrast
            + min(0.06, 0.06 * e.spatial_hint)
        )
        return min(1.0, 0.78 * e.detector_confidence + contextual)

    @classmethod
    def explain_candidate(cls, e: CandidateEvidence, *, total_score: float | None = None,
                          continuity_bonus: float = 0.0, mode: str = "baseline") -> dict:
        """Return transparent factor contributions (never a calibrated probability)."""
        if mode == "adaptive_v2":
            raw_score = cls._score_v2(e) if total_score is None else total_score
            return {
                "track_id": e.track_id,
                "detector_term": round(0.78 * e.detector_confidence, 4),
                "teaching_zone_term": round(0.14 * float(e.teaching_zone), 4),
                "teacher_desk_term": round(0.12 * float(e.teacher_desk), 4),
                "board_area_term": round(0.12 * float(e.board_area), 4),
                "front_of_room_term": round(0.04 * float(e.at_front_of_room), 4),
                "role_hint_term": round(0.10 * e.role_hint, 4),
                "posture_term": round(0.05 * e.posture_hint, 4),
                "behavior_term": round(0.05 * e.behavior_hint, 4),
                "lecture_context_term": round(0.04 * e.lecture_context_hint, 4),
                "seated_crowd_contrast_term": round(0.05 * e.seated_crowd_contrast, 4),
                "posture_label": e.posture_label,
                "dwell_seconds": round(e.dwell_seconds, 2),
                "spatial_support_term": round(min(0.06, 0.06 * e.spatial_hint), 4),
                "continuity_bonus": round(continuity_bonus, 4),
                "heuristic_score": round(min(1.0, raw_score), 4),
                "calibrated_probability": False,
            }
        raw_score = cls._score(e) if total_score is None else total_score
        spatial_support = round(min(0.06, 0.06 * e.spatial_hint), 4) if mode == "temporal_spatial" else 0.0
        return {
            "track_id": e.track_id,
            "detector_term": round(0.72 * e.detector_confidence, 4),
            "teaching_zone_term": round(0.16 * float(e.teaching_zone), 4),
            "front_of_room_term": round(0.10 * float(e.at_front_of_room), 4),
            "role_hint_term": round(0.12 * e.role_hint, 4),
            "posture_term": round(0.05 * e.posture_hint, 4),
            "posture_label": e.posture_label,
            "dwell_seconds": round(e.dwell_seconds, 2),
            "spatial_support_term": spatial_support,
            "continuity_bonus": round(continuity_bonus, 4),
            "heuristic_score": round(min(1.0, raw_score), 4),
            "calibrated_probability": False,
        }

    def _temporal_score(self, e: CandidateEvidence) -> float:
        if self.config.mode in {"adaptive_v2", "adaptive_v3"}:
            return self._score_v2(e)
        score = self._score(e)
        if self.config.mode == "temporal_spatial":
            # Spatial evidence is capped support; occupancy cannot accumulate without limit.
            score = min(1.0, score + min(.06, .06 * e.spatial_hint))
        return score

    def update(self, timestamp: float, evidence: list[CandidateEvidence]) -> TeacherDecision:
        if self.config.mode in {"adaptive_v2", "adaptive_v3"}:
            return self._update_adaptive_v2(timestamp, evidence)
        if self.config.mode in {"temporal", "temporal_spatial"}:
            return self._update_temporal(timestamp, evidence)
        return self._update_baseline(timestamp, evidence)

    def _update_baseline(self, timestamp: float, evidence: list[CandidateEvidence]) -> TeacherDecision:
        if timestamp < 0:
            raise ValueError("timestamp must be non-negative")
        visible = {e.track_id for e in evidence if e.timestamp == timestamp}
        for e in evidence:
            if e.timestamp > timestamp:
                raise ValueError("evidence cannot be from the future")
            history = self._history.setdefault(e.track_id, deque(maxlen=self.history_capacity))
            if history and e.timestamp - history[-1][0] > self.window_seconds:
                history.clear()
            if e.detector_confidence < MIN_ROLE_CONFIDENCE:
                history.clear()
                if self._current == e.track_id:
                    self._current = None
            else:
                history.append((e.timestamp, self._score(e)))
        cutoff = timestamp - self.window_seconds
        scores: dict[str, float] = {}
        for track_id, history in list(self._history.items()):
            while history and history[0][0] < cutoff:
                history.popleft()
            if history and track_id in visible:
                scores[track_id] = sum(score for _, score in history) / len(history)
            elif not history:
                if self._current == track_id:
                    self._current = None
                del self._history[track_id]
        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        if not ranked:
            return TeacherDecision(timestamp, None, 0.0, "unknown_no_candidate", scores,
                                   "insufficient_teacher_evidence")
        ev_map = {e.track_id: {"factor_breakdown": self.explain_candidate(e, total_score=scores.get(e.track_id), continuity_bonus=self.continuity_bonus if e.track_id == self._current else 0.0, mode=self.config.mode)} for e in evidence if e.timestamp == timestamp}
        leader, confidence = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if leader == self._current:
            confidence = min(1.0, confidence + self.continuity_bonus)
        if confidence < self.minimum_confidence:
            return TeacherDecision(timestamp, None, confidence, "unknown_low_confidence", scores,
                                   "insufficient_teacher_evidence", ev_map)
        if len(ranked) > 1 and scores[leader] - second < self.ambiguity_margin:
            return TeacherDecision(timestamp, None, confidence, "unknown_competing_candidates", scores,
                                   "competing_candidates", ev_map)
        if len({t for t, _ in self._history[leader]}) < self.minimum_samples:
            return TeacherDecision(timestamp, None, confidence, "teacher_candidate", scores,
                                   "insufficient_teacher_evidence", ev_map)
        self._current = leader
        return TeacherDecision(timestamp, leader, confidence, "teacher_selected", scores,
                               "stable_teacher_evidence", ev_map)

    def _update_temporal(self, timestamp: float, evidence: list[CandidateEvidence]) -> TeacherDecision:
        if not math.isfinite(timestamp) or timestamp < 0:
            raise ValueError("timestamp must be finite and non-negative")
        if any(e.timestamp > timestamp for e in evidence):
            raise ValueError("evidence cannot be from the future")
        current: dict[str, CandidateEvidence] = {e.track_id: e for e in evidence if e.timestamp == timestamp}
        cfg = self.config
        released_roles = set()
        confirmed_tracks = set()
        for track_id, item in current.items():
            previous_observation = self._last_observation.get(track_id)
            if (previous_observation is not None
                    and item.timestamp - previous_observation > cfg.freshness_seconds):
                self._temporal.get(track_id, deque()).clear()
                self._contradictions[track_id] = 0
                self._origins[track_id] = item.timestamp
                if self._current == track_id:
                    self._current = None
            self._origins.setdefault(track_id, item.timestamp)
            self._last_observation[track_id] = item.timestamp
            bucket = math.floor((item.timestamp - self._origins[track_id]) / cfg.evidence_bin_seconds + 1e-9)
            history = self._temporal.setdefault(track_id, deque(maxlen=cfg.history_capacity))
            if history and history[-1].bucket == bucket:
                # Multiple correlated predictions inside one source-time bin count once.
                continue
            is_contradiction = item.contradictory or not item.continuity_reliable
            if is_contradiction:
                if self._current == track_id:
                    confirmed_tracks.add(track_id)
                self._contradictions[track_id] = self._contradictions.get(track_id, 0) + 1
                score = 0.0
            elif item.competing:
                score = 0.0
            else:
                self._contradictions[track_id] = 0
                score = self._temporal_score(item) * item.spatial_reliability
            history.append(_TemporalObservation(item.timestamp, bucket, score,
                                                item.detector_confidence, is_contradiction,
                                                item.competing, item.continuity_reliable,
                                                item.spatial_reliability))
            if (self._current == track_id
                    and self._contradictions[track_id] >= cfg.release_contradiction_bins):
                released_roles.add(track_id)
                self._current = None
                history.clear()

        cutoff = timestamp - cfg.window_seconds
        for track_id, history in list(self._temporal.items()):
            while history and history[0].timestamp < cutoff:
                history.popleft()
            last_seen = self._last_observation.get(track_id)
            if last_seen is None or timestamp - last_seen > cfg.freshness_seconds:
                if self._current == track_id:
                    self._current = None
                del self._temporal[track_id]
                self._last_observation.pop(track_id, None)
                self._origins.pop(track_id, None)
                self._contradictions.pop(track_id, None)

        scores: dict[str, float] = {}
        details: dict[str, dict] = {}
        for track_id, history in self._temporal.items():
            positives = [row for row in history if not row.contradictory and not row.competing
                         and row.continuity_reliable]
            if positives:
                scores[track_id] = sum(row.score for row in positives) / len(positives)
            details[track_id] = {
                "raw_detector_confidence": current[track_id].detector_confidence if track_id in current else None,
                "positive_time_bins": len(positives),
                "positive_span_seconds": (positives[-1].timestamp - positives[0].timestamp) if len(positives) > 1 else 0.0,
                "last_observation_age_seconds": timestamp - self._last_observation[track_id],
                "missing_observation_seconds": (0.0 if track_id in current else
                                                timestamp - self._last_observation[track_id]),
                "raw_confidence_history": [row.raw_confidence for row in history],
                "contradiction_bins": self._contradictions.get(track_id, 0),
                "heuristic_role_score": scores.get(track_id),
                "currently_observed": track_id in current,
                "spatial_reliability": (history[-1].spatial_reliability if history else None),
                "track_continuity_reliable": (history[-1].continuity_reliable if history else None),
                "competing": any(row.competing for row in history),
                "factor_breakdown": (
                    self.explain_candidate(current[track_id], total_score=scores.get(track_id), mode=self.config.mode)
                    if track_id in current
                    else None
                ),
            }

        # Expired histories are removed above. Missing detections are uncertainty, never a negative vote.
        if not current:
            if self._current is None and not self._temporal:
                return TeacherDecision(timestamp, None, 0.0, "role_evidence_expired",
                                       scores, "role_confirmation_expired", details)
            return TeacherDecision(timestamp, None, 0.0, "temporarily_uncertain",
                                   scores, "missing_candidate_observation", details)

        competing = any(item.competing for item in current.values())
        if competing:
            self._current = None
            return TeacherDecision(timestamp, None, 0.0, "unknown_competing_candidates",
                                   scores, "competing_candidates", details)
        continuity_unreliable = any(not item.continuity_reliable for item in current.values())
        if continuity_unreliable:
            return TeacherDecision(timestamp, None, 0.0, "temporarily_uncertain",
                                   scores, "unreliable_track_continuity", details)
        contradicted = [tid for tid, item in current.items() if item.contradictory]
        if contradicted:
            released = any(tid in released_roles for tid in contradicted)
            uncertain_confirmed = any(tid in confirmed_tracks for tid in contradicted)
            return TeacherDecision(timestamp, None, 0.0,
                                   "disputed_role" if released else
                                   "temporarily_uncertain" if uncertain_confirmed else "candidate_rejected",
                                   scores, "contradictory_observations" if released else "contradictory_observation",
                                   details)

        if self._current in current and scores.get(self._current, 0.0) < cfg.release_score:
            score = scores.get(self._current, 0.0)
            self._current = None
            return TeacherDecision(timestamp, None, score, "disputed_role", scores,
                                   "contradictory_observations", details)

        eligible = []
        for track_id, score in scores.items():
            history = self._temporal[track_id]
            positives = [row for row in history if not row.contradictory and not row.competing
                         and row.continuity_reliable]
            span = positives[-1].timestamp - positives[0].timestamp if len(positives) > 1 else 0.0
            required_span = max(0, cfg.confirmation_observations - 1) * cfg.evidence_bin_seconds
            decision_threshold = cfg.release_score if track_id == self._current else cfg.minimum_confidence
            if (track_id in current and len(positives) >= cfg.confirmation_observations
                    and span + 1e-9 >= required_span and score >= decision_threshold):
                eligible.append((track_id, score))
        eligible.sort(key=lambda row: row[1], reverse=True)

        if not eligible:
            return TeacherDecision(timestamp, None, max(scores.values(), default=0.0),
                                   "candidate_accumulating", scores,
                                   "insufficient_teacher_evidence", details)
        leader, score = eligible[0]
        if len(eligible) > 1 and eligible[0][1] - eligible[1][1] < cfg.ambiguity_margin:
            self._current = None
            return TeacherDecision(timestamp, None, score, "unknown_competing_candidates",
                                   scores, "competing_candidates", details)
        self._current = leader
        return TeacherDecision(timestamp, leader, score, "teacher_selected",
                               scores, "stable_teacher_evidence", details)

    def _update_adaptive_v2(self, timestamp: float, evidence: list[CandidateEvidence]) -> TeacherDecision:
        """Adaptive V2 role fusion with persistent primary tracking and controlled decay."""
        if not math.isfinite(timestamp) or timestamp < 0:
            raise ValueError("timestamp must be finite and non-negative")
        if any(e.timestamp > timestamp for e in evidence):
            raise ValueError("evidence cannot be from the future")
        current: dict[str, CandidateEvidence] = {e.track_id: e for e in evidence if e.timestamp == timestamp}
        cfg = self.config
        for track_id, item in current.items():
            previous_observation = self._last_observation.get(track_id)
            if previous_observation is not None and item.timestamp - previous_observation > max(cfg.freshness_seconds, cfg.role_continuity_hold_seconds):
                self._temporal.get(track_id, deque()).clear()
                self._contradictions[track_id] = 0
                self._origins[track_id] = item.timestamp
                if self._current == track_id:
                    self._current = None
                    self._last_confirmed_ts = None
            self._origins.setdefault(track_id, item.timestamp)
            self._last_observation[track_id] = item.timestamp
            bucket = math.floor((item.timestamp - self._origins[track_id]) / cfg.evidence_bin_seconds + 1e-9)
            history = self._temporal.setdefault(track_id, deque(maxlen=cfg.history_capacity))
            if history and history[-1].bucket == bucket:
                continue
            # Confirmed primary track is retained down to retention_confidence_floor without marking contradictory.
            is_confirmed_current = (track_id == self._current) or item.previously_confirmed
            is_contradiction = item.contradictory and not (is_confirmed_current and item.detector_confidence >= cfg.retention_confidence_floor)
            if is_contradiction:
                self._contradictions[track_id] = self._contradictions.get(track_id, 0) + 1
                score = 0.0
            else:
                self._contradictions[track_id] = 0
                score = self._score_v2(item) * item.spatial_reliability
                if cfg.mode == "adaptive_v3" and not item.competing:
                    score = min(1.0, score + cfg.person_association_bonus * float(item.role_hint > 0))
                if is_confirmed_current:
                    score = min(1.0, score + cfg.continuity_bonus)
            history.append(_TemporalObservation(item.timestamp, bucket, score,
                                                item.detector_confidence, is_contradiction,
                                                item.competing, item.continuity_reliable,
                                                item.spatial_reliability, item.box_height_fraction))
            if cfg.mode == "adaptive_v3":
                # In adaptive_v3, release confirmed role only after hold timeout or repeated strong contradictions.
                if (self._current == track_id and self._contradictions[track_id] >= cfg.release_contradiction_bins
                        and (self._last_confirmed_ts is None or (timestamp - self._last_confirmed_ts) > cfg.role_continuity_hold_seconds)):
                    self._current = None
                    self._last_confirmed_ts = None
                    history.clear()
            elif self._current == track_id and self._contradictions[track_id] >= cfg.release_contradiction_bins:
                self._current = None
                self._last_confirmed_ts = None
                history.clear()

        cutoff = timestamp - cfg.window_seconds
        retain_limit = max(cfg.freshness_seconds, cfg.role_continuity_hold_seconds)
        for track_id, history in list(self._temporal.items()):
            while history and history[0].timestamp < cutoff:
                history.popleft()
            last_seen = self._last_observation.get(track_id)
            max_age = retain_limit if track_id == self._current else cfg.freshness_seconds
            if last_seen is None or timestamp - last_seen > max_age:
                if self._current == track_id:
                    self._current = None
                    self._last_confirmed_ts = None
                del self._temporal[track_id]
                self._last_observation.pop(track_id, None)
                self._origins.pop(track_id, None)
                self._contradictions.pop(track_id, None)

        scores: dict[str, float] = {}
        details: dict[str, dict] = {}
        recent_candidates: dict[str, tuple[float, float, int]] = {}
        for track_id, history in self._temporal.items():
            positives = [row for row in history if not row.contradictory and row.continuity_reliable]
            if positives:
                scores[track_id] = sum(row.score for row in positives) / len(positives)
            if cfg.perspective_ambiguity and positives and scores[track_id] >= cfg.minimum_confidence:
                fresh = [row for row in positives if timestamp - row.timestamp <= cfg.freshness_seconds
                         and row.box_height_fraction is not None and not row.competing]
                if fresh and (height := fresh[-1].box_height_fraction) is not None:
                    recent_candidates[track_id] = height, scores[track_id], len(fresh)
            details[track_id] = {
                "raw_detector_confidence": current[track_id].detector_confidence if track_id in current else None,
                "positive_time_bins": len(positives),
                "positive_span_seconds": (positives[-1].timestamp - positives[0].timestamp) if len(positives) > 1 else 0.0,
                "last_observation_age_seconds": timestamp - self._last_observation[track_id],
                "missing_observation_seconds": (0.0 if track_id in current else timestamp - self._last_observation[track_id]),
                "heuristic_role_score": scores.get(track_id),
                "currently_observed": track_id in current,
                "factor_breakdown": (
                    self.explain_candidate(current[track_id], total_score=scores.get(track_id),
                                           continuity_bonus=cfg.continuity_bonus if track_id == self._current else 0.0,
                                           mode="adaptive_v2")
                    if track_id in current else None
                ),
            }
        ranked = [{"track_id": tid, "heuristic_score": round(sc, 4)} for tid, sc in sorted(scores.items(), key=lambda x: x[1], reverse=True)]

        # Operator-assisted track confirmation takes precedence when active on that track.
        if self._operator_track and self._operator_track in current:
            sc = max(scores.get(self._operator_track, 0.0), cfg.minimum_confidence)
            self._current = self._operator_track
            self._last_confirmed_ts = timestamp
            self._last_confirmed_score = sc
            return TeacherDecision(timestamp, self._operator_track, sc, "teacher_selected",
                                   scores, "operator_assisted_confirmation", details, ranked, operator_assisted=True)

        # Controlled role-continuity decay during brief detector misses for an already-confirmed teacher.
        if not current:
            if (self._current is not None and self._last_confirmed_ts is not None
                    and (timestamp - self._last_confirmed_ts) <= cfg.role_continuity_hold_seconds):
                age = max(0.0, timestamp - self._last_confirmed_ts)
                decayed = max(0.0, self._last_confirmed_score - cfg.continuity_decay_per_second * age)
                if decayed >= cfg.release_score:
                    return TeacherDecision(timestamp, self._current, decayed, "teacher_selected",
                                           scores, "role_continuity_hold", details, ranked)
            if self._current is None and not self._temporal:
                return TeacherDecision(timestamp, None, 0.0, "role_evidence_expired",
                                       scores, "role_confirmation_expired", details, ranked)
            return TeacherDecision(timestamp, None, 0.0, "temporarily_uncertain",
                                   scores, "missing_candidate_observation", details, ranked)

        eligible = []
        perspective_blocked = False
        for track_id, score in scores.items():
            history = self._temporal[track_id]
            positives = [row for row in history if not row.contradictory and row.continuity_reliable]
            span = positives[-1].timestamp - positives[0].timestamp if len(positives) > 1 else 0.0
            required_span = (
                cfg.confirmation_span_seconds
                if cfg.mode == "adaptive_v3"
                else max(0, cfg.confirmation_observations - 1) * cfg.evidence_bin_seconds
            )
            is_cur = (track_id == self._current) or (cfg.mode == "adaptive_v3" and track_id in current and current[track_id].previously_confirmed)
            threshold = cfg.release_score if is_cur else cfg.minimum_confidence
            acq_ok = (len(positives) >= cfg.confirmation_observations and span + 1e-9 >= required_span)
            if track_id in current and (is_cur or acq_ok) and score >= threshold:
                item = current[track_id]
                height = item.box_height_fraction
                # Fragmented smaller detections can make a large foreground candidate ambiguous.
                # These samples suppress acquisition without merging tracks or crediting presence.
                if (cfg.perspective_ambiguity and not is_cur and not item.teaching_zone
                        and height is not None and height >= .25
                        and sum(bins for other, (other_height, other_score, bins) in recent_candidates.items()
                                if other != track_id and other_height * 2 <= height and score - other_score <= .18) >= 2):
                    details[track_id]["acquisition_block"] = "competing_candidate_at_different_scale"
                    perspective_blocked = True
                    continue
                eligible.append((track_id, score))
        eligible.sort(key=lambda row: row[1], reverse=True)
        if cfg.mode == "adaptive_v3" and self._current is not None:
            retained = next(((tid, score) for tid, score in eligible if tid == self._current), None)
            if retained and not current[retained[0]].competing and current[retained[0]].continuity_reliable:
                # Allow controlled primary-candidate switching when an alternative track
                # demonstrates sustained superiority by >= switch_margin.
                challenger = next(((tid, sc) for tid, sc in eligible if tid != self._current), None)
                if challenger is not None:
                    c_pos = [row for row in self._temporal[challenger[0]] if not row.contradictory and row.continuity_reliable]
                    if (len(c_pos) >= cfg.switch_confirmation_observations
                            and (challenger[1] - retained[1]) >= cfg.switch_margin):
                        self._current = challenger[0]
                        self._last_confirmed_ts = timestamp
                        self._last_confirmed_score = challenger[1]
                        return TeacherDecision(timestamp, challenger[0], challenger[1], "teacher_selected",
                                               scores, "primary_candidate_switched", details, ranked)
                self._last_confirmed_ts = timestamp
                self._last_confirmed_score = retained[1]
                return TeacherDecision(timestamp, retained[0], retained[1], "teacher_selected",
                                       scores, "persistent_primary_retained", details, ranked)
        if not eligible:
            # Hold confirmed role briefly if currently occluded/below threshold within hold window.
            if (self._current is not None and self._last_confirmed_ts is not None
                    and (timestamp - self._last_confirmed_ts) <= cfg.role_continuity_hold_seconds):
                age = max(0.0, timestamp - self._last_confirmed_ts)
                decayed = max(0.0, self._last_confirmed_score - cfg.continuity_decay_per_second * age)
                if decayed >= cfg.release_score:
                    return TeacherDecision(timestamp, self._current, decayed, "teacher_selected",
                                           scores, "role_continuity_hold", details, ranked)
            if perspective_blocked:
                return TeacherDecision(timestamp, None, max(scores.values(), default=0.0),
                                       "unknown_competing_candidates", scores,
                                       "competing_candidate_at_different_scale", details, ranked)
            return TeacherDecision(timestamp, None, max(scores.values(), default=0.0),
                                   "candidate_accumulating", scores, "insufficient_teacher_evidence", details, ranked)

        leader, score = eligible[0]
        if len(eligible) > 1 and (eligible[0][1] - eligible[1][1]) < cfg.ambiguity_margin:
            # If the existing confirmed primary track is one of the top two, keep it unless clearly overtaken.
            if self._current is not None and self._current in {eligible[0][0], eligible[1][0]} and self._last_confirmed_ts is not None and (timestamp - self._last_confirmed_ts) <= cfg.role_continuity_hold_seconds:
                self._last_confirmed_ts = timestamp
                return TeacherDecision(timestamp, self._current, scores[self._current], "teacher_selected",
                                       scores, "persistent_primary_retained", details, ranked)
            self._current = None
            return TeacherDecision(timestamp, None, score, "unknown_competing_candidates",
                                   scores, "competing_candidates", details, ranked)

        self._current = leader
        self._last_confirmed_ts = timestamp
        self._last_confirmed_score = score
        return TeacherDecision(timestamp, leader, score, "teacher_selected",
                               scores, "stable_teacher_evidence", details, ranked)

    def invalidate(self, track_id: str) -> None:
        self._history.pop(track_id, None)
        self._temporal.pop(track_id, None)
        self._origins.pop(track_id, None)
        self._last_observation.pop(track_id, None)
        self._contradictions.pop(track_id, None)
        if self._current == track_id:
            self._current = None
            self._last_confirmed_ts = None

    def support_start(self, track_id: str) -> float:
        """Earliest retained direct evidence for the current role decision."""
        if self.config.mode in {"temporal", "temporal_spatial", "adaptive_v2", "adaptive_v3"}:
            rows = self._temporal.get(track_id) or ()
            for row in rows:
                if not row.contradictory and not row.competing and row.continuity_reliable:
                    return row.timestamp
            if rows:
                return rows[0].timestamp
            return self._last_confirmed_ts if self._last_confirmed_ts is not None else 0.0
        return self._history[track_id][0][0]

    def reset_role(self) -> None:
        """Discard all role evidence at the lecture boundary."""
        self._history.clear()
        self._temporal.clear()
        self._origins.clear()
        self._last_observation.clear()
        self._contradictions.clear()
        self._current = None
        self._last_confirmed_ts = None
        self._last_confirmed_score = 0.0
        self._operator_track = None

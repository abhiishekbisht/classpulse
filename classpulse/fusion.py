"""Optional same-class suppression and one-to-one teacher/person association."""
from dataclasses import dataclass
from math import hypot, sqrt
from time import monotonic, perf_counter
from typing import Literal
from .detectors import Detector, Frame, Prediction, ModelError
from .tracking import intersection_over_union, maximum_weight_one_to_one
from .performance import PerformanceRecorder


@dataclass(frozen=True)
class Candidate:
    teacher: Prediction
    person: Prediction | None
    agreement: str
    ambiguous: bool = False
    role_eligible: bool = True
    association_state: str = "teacher_without_person"
    competing_teacher_count: int = 1


@dataclass(frozen=True)
class AssociationEvidence:
    frame_id: int
    timestamp: float
    state: str
    teacher: Prediction | None = None
    person: Prediction | None = None
    score: float | None = None
    competing_teacher_count: int = 0
    association_state: str | None = None


def physical_observations(candidates: list[Candidate], people: list[Prediction]) -> tuple[list[Candidate], list[Prediction]]:
    """Keep raw candidates separate from the observations sent to the person tracker."""
    direct = []
    for candidate in candidates:
        box = candidate.person.box if candidate.person else candidate.teacher.box
        # An unmatched, strongly overlapping person supplies geometry only. The
        # teacher score stays in the raw detector output when fusion could not pair it.
        if candidate.person is None and any(
            intersection_over_union(box, person.box) >= .65 for person in people
        ):
            continue
        if any(intersection_over_union(box, row.person.box if row.person else row.teacher.box) >= .80
               for row in direct):
            continue
        direct.append(candidate)
    return direct, people


def _containment(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float]) -> float:
    x1, y1 = max(outer[0], inner[0]), max(outer[1], inner[1])
    x2, y2 = min(outer[2], inner[2]), min(outer[3], inner[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area = max(0.0, inner[2] - inner[0]) * max(0.0, inner[3] - inner[1])
    return inter / area if area > 0.0 else 0.0


def suppress(rows: list[Prediction], threshold: float) -> list[Prediction]:
    if not 0 <= threshold <= 1:
        raise ValueError("NMS threshold must be in [0,1]")
    kept = []
    for row in sorted(rows, key=lambda r: r.confidence, reverse=True):
        if not any(other.label == row.label and intersection_over_union(row.box, other.box) > threshold for other in kept):
            kept.append(row)
    return kept


class Fusion:
    def __init__(self, primary: Detector, person: Detector | None = None, *,
                 cadence: int = 5, nms: float | None = .6, association: float = .4,
                 budget_seconds: float | None = None, clock=monotonic, resolution: int | None = None,
                 role_confirmation_confidence: float = .4, measurement_mode: str = "synthetic",
                 configuration: dict | None = None, sampling_period: float = 1.0,
                 model_checksum: str | None = None, preserve_teacher_candidates: bool = False,
                 minimum_containment: float = .85, max_center_distance: float = .08,
                 max_relative_area: float = 25.0, ambiguity_margin: float = .05,
                 selective_crop_fallback: bool = False,
                 crop_region: tuple[float, float, float, float] | None = None,
                 suppress_unmatched_halos: bool = False,
                 halo_suppression_mode: Literal["one_way", "symmetric", "evidence_guarded"] = "symmetric"):
        if (cadence < 1 or not 0 < association <= 1 or not 0 <= role_confirmation_confidence <= 1
                or nms is not None and not 0 <= nms <= 1
                or not 0 <= minimum_containment <= 1 or not 0 < max_center_distance <= 1
                or max_relative_area < 1 or not 0 <= ambiguity_margin <= 1
                or halo_suppression_mode not in {"one_way", "symmetric", "evidence_guarded"}):
            raise ValueError("Invalid fusion settings")
        self.primary, self.person = primary, person
        self.cadence, self.nms, self.association = cadence, nms, association
        self.budget_seconds, self.clock = budget_seconds, clock
        self.unmatched_people = []
        self.actual_device = None
        self.actual_devices: dict[str, str | None] = {"teacher": None, "person": None}
        self.resolution = resolution
        self.role_confirmation_confidence = role_confirmation_confidence
        self.preserve_teacher_candidates = preserve_teacher_candidates
        self.minimum_containment = minimum_containment
        self.max_center_distance = max_center_distance
        self.max_relative_area = max_relative_area
        self.ambiguity_margin = ambiguity_margin
        self.selective_crop_fallback = selective_crop_fallback
        self.crop_region = crop_region
        self.suppress_unmatched_halos = suppress_unmatched_halos
        self.halo_suppression_mode = halo_suppression_mode
        self.evidence: list[AssociationEvidence] = []
        self.raw_teacher_candidates: list[Prediction] = []
        self.stale_people: list[Prediction] = []
        self.coordinate_mismatches: list[Prediction] = []
        self.secondary_state = "disabled" if person is None else "not_observed_this_frame"
        spec = getattr(primary, "spec", None)
        self.performance = PerformanceRecorder(mode=measurement_mode,
                                               model_checksum=model_checksum or getattr(spec, "sha256", None),
                                               configuration=configuration or {},
                                               sampling_period=sampling_period)
        self.over_budget = False
        self.calls = 0
        self.secondary_error: str | None = None

    def predict(self, frame: Frame) -> list[Candidate]:
        self.performance.begin()
        measured_started = perf_counter()
        started = self.clock()
        request_resolution = getattr(self.primary, "request_resolution", None)
        if self.resolution and callable(request_resolution):
            request_resolution(max(32,self.resolution//64*32) if self.over_budget else self.resolution)
        teachers = [r for r in self.primary.predict(frame) if r.label == "teacher"
                    and r.frame_id == frame.identifier and r.timestamp == frame.timestamp]
        if (self.selective_crop_fallback and self.crop_region is not None
                and not any(r.confidence >= self.role_confirmation_confidence for r in teachers)):
            from .detectors import selective_crop_predict
            teachers = [r for r in selective_crop_predict(self.primary, frame, self.crop_region, existing=teachers)
                        if r.label == "teacher" and r.frame_id == frame.identifier and r.timestamp == frame.timestamp]
        primary_device = getattr(self.primary,"actual_device",None)
        if isinstance(primary_device,str):
            self.actual_devices["teacher"] = primary_device
        original = teachers
        self.raw_teacher_candidates = list(original)
        if self.nms is not None and not self.preserve_teacher_candidates:
            teachers = suppress(teachers, self.nms)
        teachers.sort(key=lambda r: r.confidence, reverse=True)
        people = []
        status = "unchecked"
        secondary_timing = {}
        person_observed = False
        self.secondary_state = ("failed" if self.secondary_error else "disabled") if self.person is None else "not_observed_this_frame"
        self.stale_people = []
        self.coordinate_mismatches = []
        if (self.person and self.calls % self.cadence == 0 and
                (self.budget_seconds is None or self.clock()-started < self.budget_seconds)):
            try:
                person_rows = [p for p in self.person.predict(frame) if p.label == "person"]
                self.stale_people = [p for p in person_rows if p.frame_id != frame.identifier
                                     or p.timestamp != frame.timestamp]
                current_people = [p for p in person_rows if p.frame_id == frame.identifier
                                  and p.timestamp == frame.timestamp]
                teacher_coords = {r.coordinate_reference for r in teachers}
                self.coordinate_mismatches = [p for p in current_people if teacher_coords
                                              and p.coordinate_reference not in teacher_coords]
                people = [p for p in current_people if not teacher_coords
                          or p.coordinate_reference in teacher_coords]
                secondary_timing = getattr(self.person, "last_timing", {})
                person_device = getattr(self.person,"actual_device",None)
                if isinstance(person_device,str):
                    self.actual_devices["person"] = person_device
                status = "unmatched"
                person_observed = True
                self.secondary_state = "observed"
            except (ModelError, RuntimeError, OSError, ValueError) as exc:
                self.secondary_error = str(exc)
                self.person = None
                status = "failed"
                self.secondary_state = "failed"
        self.calls += 1
        result = []
        association_started = perf_counter()
        edges = []
        if person_observed:
            for ti, teacher in enumerate(teachers):
                for pi, person in enumerate(people):
                    score = self._association_score(teacher, person, frame)
                    if score is not None:
                        edges.append((score, ti, pi))
        by_teacher = {ti: sorted((edge for edge in edges if edge[1] == ti), reverse=True)
                      for ti in range(len(teachers))}
        by_person = {pi: sorted((edge for edge in edges if edge[2] == pi), reverse=True)
                     for pi in range(len(people))}
        ambiguous_teachers, ambiguous_people = set(), set()
        for ti, ranked in by_teacher.items():
            if len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= self.ambiguity_margin:
                ambiguous_teachers.add(ti)
                ambiguous_people.update(edge[2] for edge in ranked)
        for pi, ranked in by_person.items():
            if len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= self.ambiguity_margin:
                ambiguous_people.add(pi)
                ambiguous_teachers.update(edge[1] for edge in ranked)
        shadow_iou = self.nms if self.nms is not None else .5
        for ti, teacher in enumerate(teachers):
            for other_i, other in enumerate(teachers):
                if ti != other_i and intersection_over_union(teacher.box, other.box) > shadow_iou:
                    ambiguous_teachers.add(ti)
        scores = {(ti, pi):score for score, ti, pi in edges
                  if ti not in ambiguous_teachers and pi not in ambiguous_people}
        matrix = [[scores.get((ti,pi),0.0) for pi in range(len(people))]
                  for ti in range(len(teachers))]
        matches = maximum_weight_one_to_one(matrix)
        assignments = {ti:(pi,matrix[ti][pi]) for ti,pi in matches.items()}
        assigned_people = set(matches.values())
        suppressed_halos: dict[int, tuple[int, int]] = {}
        if self.suppress_unmatched_halos and person_observed and assignments:
            for ti, teacher in enumerate(teachers):
                if ti in assignments:
                    continue
                for other_ti, (other_pi, _) in assignments.items():
                    if other_ti == ti:
                        continue
                    pbox = people[other_pi].box
                    containment = _containment(teacher.box, pbox)
                    if self.halo_suppression_mode == "symmetric":
                        containment = max(containment, _containment(pbox, teacher.box))
                    if self.halo_suppression_mode == "evidence_guarded":
                        assigned_teacher = teachers[other_ti]
                        matched_score = assignments[other_ti][1]
                        candidate_score = self._association_score(teacher, people[other_pi], frame)
                        if (
                            teacher.confidence >= assigned_teacher.confidence
                            or matched_score < self.association
                            or candidate_score is None
                            or candidate_score < self.association
                            or ti in ambiguous_teachers
                        ):
                            continue
                    if containment >= 0.80 and not any(
                        pj != other_pi and max(
                            _containment(teacher.box, people[pj].box),
                            _containment(people[pj].box, teacher.box),
                        ) >= 0.50
                        for pj in range(len(people))
                    ):
                        suppressed_halos[ti] = (other_ti, other_pi)
                        break
        unmatched_people = []
        self.evidence = []
        for person in self.stale_people:
            self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp,
                                    "stale_person_observation", None, person, None, len(teachers)))
        for person in self.coordinate_mismatches:
            self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp,
                                   "coordinate_mismatch", None, person, None, len(teachers)))
        for ti, (other_ti, other_pi) in suppressed_halos.items():
            self.evidence.append(AssociationEvidence(
                frame.identifier,
                frame.timestamp,
                "unmatched_halo_suppressed",
                teachers[ti],
                people[other_pi],
                assignments[other_ti][1],
                len(teachers),
                f"{self.halo_suppression_mode}_containment",
            ))
        for ti, teacher in enumerate(teachers):
            if ti in suppressed_halos:
                continue
            match = None
            score = None
            ambiguous = ti in ambiguous_teachers
            shadowed = any(other is not teacher and other.box != teacher.box
                           and intersection_over_union(teacher.box, other.box) > shadow_iou
                           for other in original)
            if ti in assignments:
                pi, score = assignments[ti]
                match = people[pi]
            if ambiguous or shadowed:
                evidence_state = "ambiguous_association"
                agreement = "ambiguous"
            elif match is not None:
                evidence_state = "teacher_person_associated"
                agreement = "matched"
            elif self.coordinate_mismatches:
                evidence_state = "coordinate_mismatch"
                agreement = "unmatched"
            elif self.secondary_state == "failed":
                evidence_state = "secondary_detector_failed"
                agreement = "unchecked"
            elif self.secondary_state == "disabled":
                evidence_state = "person_detector_disabled"
                agreement = "unchecked"
            elif not person_observed:
                evidence_state = "person_observation_missing"
                agreement = "unchecked"
            elif self.stale_people:
                evidence_state = "stale_person_observation"
                agreement = "unmatched"
            else:
                evidence_state = "teacher_without_person"
                agreement = "unmatched"
            result.append(Candidate(teacher, match, agreement, ambiguous or shadowed,
                                    teacher.confidence >= self.role_confirmation_confidence,
                                    evidence_state, len(teachers)))
            self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp,
                                    "multiple_competing_teacher_candidates" if len(teachers) > 1 else evidence_state,
                                    teacher, match, score, len(teachers), evidence_state))
        for pi, person in enumerate(people):
            if pi not in assigned_people:
                unmatched_people.append(person)
                state = "ambiguous_association" if pi in ambiguous_people else "person_without_teacher_evidence"
                self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp, state,
                                                          None, person, None, len(teachers)))
        if not teachers and not people and person_observed:
            self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp,
                                    "no_detections_observed"))
        elif not teachers and not person_observed:
            self.evidence.append(AssociationEvidence(frame.identifier, frame.timestamp,
                                    "person_observation_missing" if self.person else self.secondary_state))
        association_ms = (perf_counter() - association_started) * 1000
        self.unmatched_people = unmatched_people
        if self.budget_seconds is not None:
            self.over_budget = self.clock()-started >= self.budget_seconds
        total_ms = (perf_counter() - measured_started) * 1000
        timing = getattr(self.primary, "last_timing", {})
        if not isinstance(timing, dict):
            timing = {}
        if not isinstance(secondary_timing, dict):
            secondary_timing = {}
        timings_by_model = {"teacher": timing,
                            "person": secondary_timing if person_observed else {}}
        def stage(name):
            return sum((values.get(name) or 0) for values in timings_by_model.values())
        preprocessing_ms = stage("preprocessing_ms")
        inference_ms = stage("inference_ms")
        postprocessing_ms = stage("postprocessing_ms")
        actual_device = self.actual_devices["teacher"]
        self.performance.add(timestamp=frame.timestamp, total_ms=total_ms,
                             decode_ms=frame.decode_seconds * 1000,
                             preprocessing_ms=preprocessing_ms,
                             inference_ms=inference_ms,
                             postprocessing_ms=postprocessing_ms,
                             candidate_count=len(original), retained_count=len(result),
                             observed=bool(result), skipped_frames=frame.skipped_frames,
                             initialization_by_detector={
                                 "teacher":(getattr(self.primary,"initialization_ms",0)
                                            if isinstance(getattr(self.primary,"initialization_ms",0),(int,float)) else 0),
                                 "person":(getattr(self.person,"initialization_ms",0)
                                           if person_observed and isinstance(getattr(self.person,"initialization_ms",0),(int,float)) else 0)},
                             initialization_ms=sum(value for value in (
                                 getattr(self.primary,"initialization_ms",0),
                                 getattr(self.person,"initialization_ms",0) if person_observed else 0)
                                 if isinstance(value,(int,float))),
                             detector_timings={name:{"preprocessing_ms":values.get("preprocessing_ms"),
                                "inference_ms":values.get("inference_ms"),
                                "postprocessing_ms":values.get("postprocessing_ms")}
                                for name,values in timings_by_model.items()},
                             association_ms=association_ms, person_candidates=len(people),
                             associated_person_candidates=len(assigned_people),
                             unmatched_person_candidates=len(unmatched_people))
        self.actual_device = actual_device
        return result

    def _association_score(self, teacher: Prediction, person: Prediction, frame: Frame) -> float | None:
        if (teacher.frame_id != person.frame_id or teacher.timestamp != person.timestamp
                or teacher.coordinate_reference != person.coordinate_reference):
            return None
        tx1, ty1, tx2, ty2 = teacher.box
        px1, py1, px2, py2 = person.box
        teacher_area = (tx2 - tx1) * (ty2 - ty1)
        person_area = (px2 - px1) * (py2 - py1)
        overlap_x = max(0.0, min(tx2, px2) - max(tx1, px1))
        overlap_y = max(0.0, min(ty2, py2) - max(ty1, py1))
        overlap_area = overlap_x * overlap_y
        iou = intersection_over_union(teacher.box, person.box)
        if iou >= self.association:
            return iou
        containment = overlap_area / min(teacher_area, person_area)
        tc = ((tx1 + tx2) / 2, (ty1 + ty2) / 2)
        pc = ((px1 + px2) / 2, (py1 + py2) / 2)
        shape = getattr(frame.image, "shape", None)
        diagonal = hypot(shape[1], shape[0]) if shape is not None and len(shape) >= 2 else max(
            sqrt(max(teacher_area, person_area)), 1.0)
        center_distance = hypot(tc[0] - pc[0], tc[1] - pc[1]) / max(diagonal, 1.0)
        relative_area = max(teacher_area, person_area) / max(min(teacher_area, person_area), 1e-9)
        if (containment < self.minimum_containment or center_distance > self.max_center_distance
                or relative_area > self.max_relative_area):
            return None
        proximity = max(0.0, 1 - center_distance / self.max_center_distance)
        return max(iou, .5 * containment + .5 * proximity)

    def metrics_snapshot(self) -> dict:
        return self.performance.snapshot(actual_device=self.actual_device,
             actual_devices=dict(self.actual_devices))

    def close(self) -> None:
        """Release any optional model backends when the session worker exits."""
        for detector in (self.primary,self.person):
            release=getattr(detector,"close",None)
            if release:
                release()

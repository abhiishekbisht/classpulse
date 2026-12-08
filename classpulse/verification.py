"""Opt-in, bounded secondary detector checks for ambiguous model candidates.

This module reports independent box-level corroboration only. It never changes a
primary prediction, detector confidence, or a teacher-role decision.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Sequence

from .detectors import Detector, Frame, Prediction
from .fusion import Candidate
from .tracking import Box, intersection_over_union


@dataclass(frozen=True)
class CandidateVerification:
    frame_id: int
    timestamp: float
    primary_model: str
    primary_version: str
    primary_sha256: str | None
    candidate_model: str
    candidate_confidence: float
    status: str
    explanation: str
    verifier_model: str | None = None
    verifier_version: str | None = None
    verifier_sha256: str | None = None
    verifier_confidence: float | None = None
    overlap_iou: float | None = None
    elapsed_ms: float | None = None
    budget_exceeded_after_call: bool = False
    candidate_track_id: str | None = None
    candidate_box: Box | None = None
    verifier_box: Box | None = None


class ConditionalVerifier:
    """Call a second detector at most once per eligible frame.

    Only candidates marked ambiguous by the upstream association/selection
    logic trigger inference. Cadence, a per-frame candidate cap, and a
    pre-call time budget bound work. Because detector APIs are synchronous,
    the soft per-call budget cannot cancel a model call already in progress.
    """

    def __init__(self, detector: Detector, *, cadence: int = 1,
                 inference_budget_ms: float = 100.0,
                 minimum_iou: float = 0.5, maximum_candidates: int = 8):
        if (cadence < 1 or inference_budget_ms <= 0 or minimum_iou < 0
                or minimum_iou > 1 or maximum_candidates < 1):
            raise ValueError("invalid conditional verification limits")
        self.detector = detector
        self.cadence = cadence
        self.inference_budget_ms = inference_budget_ms
        self.minimum_iou = minimum_iou
        self.maximum_candidates = maximum_candidates
        self.calls = 0

    @staticmethod
    def _provenance(detector: Detector) -> tuple[str | None, str | None, str | None]:
        spec = getattr(detector, "spec", None)
        return (getattr(spec, "identifier", None), getattr(spec, "version", None),
                getattr(spec, "sha256", None))

    def verify(self, frame: Frame, candidates: Sequence[Candidate], *,
               remaining_budget_ms: float | None = None,
               primary_model_sha256: str | None = None) -> list[CandidateVerification]:
        eligible = [row for row in candidates if row.ambiguous]
        if not eligible:
            return []
        primary_id, primary_version, primary_hash = self._provenance_from_candidates(
            eligible, primary_model_sha256)
        verifier_id, verifier_version, verifier_hash = self._provenance(self.detector)
        if frame.identifier % self.cadence:
            deferred = [CandidateVerification(frame.identifier, frame.timestamp, primary_id, primary_version,
                primary_hash, row.teacher.model, row.teacher.confidence, "deferred_by_cadence",
                "Ambiguous candidate retained; verifier cadence did not fire.", verifier_id,
                verifier_version, verifier_hash, candidate_track_id=row.teacher.track_id,
                candidate_box=row.teacher.box) for row in eligible[:self.maximum_candidates]]
            return deferred + self._capped(frame, eligible[self.maximum_candidates:], primary_id,
                primary_version, primary_hash, verifier_id, verifier_version, verifier_hash)

        selected = eligible[:self.maximum_candidates]
        capped = self._capped(frame, eligible[self.maximum_candidates:], primary_id,
            primary_version, primary_hash, verifier_id, verifier_version, verifier_hash)
        if remaining_budget_ms is not None and remaining_budget_ms <= 0:
            skipped = [CandidateVerification(frame.identifier, frame.timestamp, primary_id, primary_version,
                primary_hash, row.teacher.model, row.teacher.confidence, "skipped_budget",
                "Verifier budget was exhausted before secondary inference.", verifier_id,
                verifier_version, verifier_hash, candidate_track_id=row.teacher.track_id,
                candidate_box=row.teacher.box) for row in selected]
            return skipped + capped

        started = perf_counter()
        try:
            outputs = list(self.detector.predict(frame))
        except Exception as exc:
            elapsed = (perf_counter() - started) * 1000
            failed = [CandidateVerification(frame.identifier, frame.timestamp, primary_id, primary_version,
                primary_hash, row.teacher.model, row.teacher.confidence, "verifier_failed",
                f"Secondary detector failed ({type(exc).__name__}); primary evidence is unchanged.",
                verifier_id, verifier_version, verifier_hash, elapsed_ms=elapsed,
                candidate_track_id=row.teacher.track_id, candidate_box=row.teacher.box)
                for row in selected]
            return failed + capped
        elapsed = (perf_counter() - started) * 1000
        self.calls += 1
        budget_exceeded = elapsed > self.inference_budget_ms
        valid = [prediction for prediction in outputs
                 if prediction.frame_id == frame.identifier
                 and prediction.timestamp == frame.timestamp
                 and prediction.coordinate_reference == "source_pixels_xyxy"
                 and prediction.label == "person"]
        stale_or_mismatched = len(valid) != len(outputs)
        records = []
        for row in selected:
            primary = row.teacher
            overlaps = [(intersection_over_union(primary.box, prediction.box), prediction)
                        for prediction in valid]
            overlap, match = max(overlaps, key=lambda item: item[0], default=(0.0, None))
            if match is not None and overlap >= self.minimum_iou:
                status = "corroborated_box"
                explanation = ("Independent detector returned a same-frame box overlapping this candidate; "
                               "this does not establish teacher identity.")
            elif not valid and stale_or_mismatched:
                status = "invalid_verifier_output"
                explanation = "Verifier outputs had stale frame/time or incompatible coordinates."
            else:
                status = "no_box_corroboration"
                explanation = ("No same-frame verifier box met the IoU threshold; this is not proof of absence "
                               "or a role contradiction.")
            records.append(CandidateVerification(frame.identifier, frame.timestamp, primary_id,
                primary_version, primary_hash, primary.model, primary.confidence, status, explanation,
                verifier_id, verifier_version, verifier_hash,
                match.confidence if match is not None and overlap >= self.minimum_iou else None,
                overlap if match is not None else None, elapsed, budget_exceeded,
                primary.track_id, primary.box,
                match.box if match is not None and overlap >= self.minimum_iou else None))
        return records + capped

    @staticmethod
    def _provenance_from_candidates(candidates: Sequence[Candidate],
                                    sha256: str | None) -> tuple[str, str, str | None]:
        prediction = candidates[0].teacher
        return prediction.model, prediction.version, sha256

    @staticmethod
    def _capped(frame: Frame, rows: Sequence[Candidate], primary_id: str,
                primary_version: str, primary_hash: str | None, verifier_id: str | None,
                verifier_version: str | None, verifier_hash: str | None) -> list[CandidateVerification]:
        return [CandidateVerification(frame.identifier, frame.timestamp, primary_id, primary_version,
            primary_hash, row.teacher.model, row.teacher.confidence, "skipped_candidate_cap",
            "Per-frame ambiguous-candidate verification cap reached; candidate remains unresolved.",
            verifier_id, verifier_version, verifier_hash,
            candidate_track_id=row.teacher.track_id, candidate_box=row.teacher.box) for row in rows]

"""Isolated synthetic tests for opt-in secondary box verification."""
import unittest
from types import SimpleNamespace

from classpulse.detectors import Frame, Prediction
from classpulse.fusion import Candidate
from classpulse.verification import ConditionalVerifier


def prediction(model, label, confidence, box=(10, 10, 50, 70), *, frame_id=0,
              timestamp=0.0, coordinate="source_pixels_xyxy"):
    return Prediction(frame_id, timestamp, box, model, "v1", label, confidence,
                      "synthetic", coordinate_reference=coordinate)


def candidate(*, ambiguous=True, confidence=.44, track="t"):
    teacher = prediction("E02", "teacher", confidence)
    return Candidate(teacher, None, "unchecked", ambiguous=ambiguous,
                     association_state="ambiguous_association", competing_teacher_count=2)


class FakeVerifier:
    def __init__(self, outputs=None, error=None):
        self.outputs = list(outputs or [])
        self.error = error
        self.calls = 0
        self.spec = SimpleNamespace(identifier="generic-person", version="3", sha256="abc123")

    def predict(self, frame):
        self.calls += 1
        if self.error:
            raise self.error
        return self.outputs


class ConditionalVerificationTests(unittest.TestCase):
    def test_only_ambiguous_candidates_trigger_independent_check(self):
        detector = FakeVerifier([prediction("person-net", "person", .93)])
        verifier = ConditionalVerifier(detector, inference_budget_ms=50)
        primary = candidate(ambiguous=False)
        self.assertEqual(verifier.verify(Frame(0, 0, object()), [primary]), [])
        self.assertEqual(detector.calls, 0)
        row = candidate()
        records = verifier.verify(Frame(0, 0, object()), [row],
                                  primary_model_sha256="e02digest")
        self.assertEqual(detector.calls, 1)
        self.assertEqual(records[0].status, "corroborated_box")
        self.assertEqual(records[0].verifier_sha256, "abc123")
        self.assertEqual(records[0].primary_sha256, "e02digest")
        self.assertEqual(records[0].verifier_confidence, .93)
        self.assertEqual(records[0].candidate_confidence, .44)
        self.assertNotEqual(records[0].candidate_confidence, .44 + .93)
        self.assertEqual(row.teacher.confidence, .44)

    def test_cadence_and_remaining_budget_skip_inference_clearly(self):
        detector = FakeVerifier([prediction("person-net", "person", .9, frame_id=4, timestamp=2.0)])
        verifier = ConditionalVerifier(detector, cadence=2)
        skipped = verifier.verify(Frame(1, .5, object()), [candidate()])
        self.assertEqual(skipped[0].status, "deferred_by_cadence")
        budget = verifier.verify(Frame(2, 1.0, object()), [candidate()],
                                 remaining_budget_ms=0)
        self.assertEqual(budget[0].status, "skipped_budget")
        self.assertEqual(detector.calls, 0)
        success = verifier.verify(Frame(4, 2.0, object()), [candidate()],
                                  remaining_budget_ms=10)
        self.assertEqual(success[0].status, "corroborated_box")
        self.assertEqual(detector.calls, 1)

    def test_verifier_disagreement_is_uncertainty_not_absence_or_role_rejection(self):
        detector = FakeVerifier([prediction("person-net", "person", .91,
                                             box=(100, 100, 140, 160))])
        row = candidate()
        result = ConditionalVerifier(detector).verify(Frame(0, 0, object()), [row])[0]
        self.assertEqual(result.status, "no_box_corroboration")
        self.assertIn("not proof of absence", result.explanation)
        self.assertEqual(row.teacher.confidence, .44)

    def test_stale_frame_and_coordinate_outputs_are_not_matched(self):
        detector = FakeVerifier([prediction("person-net", "person", .99, frame_id=1),
                                 prediction("person-net", "person", .99,
                                            coordinate="cropped_image_xyxy")])
        result = ConditionalVerifier(detector).verify(Frame(0, 0, object()), [candidate()])[0]
        self.assertEqual(result.status, "invalid_verifier_output")
        self.assertIsNone(result.verifier_confidence)

    def test_detector_failure_is_reported_without_mutating_primary(self):
        row = candidate()
        detector = FakeVerifier(error=RuntimeError("fixture error"))
        result = ConditionalVerifier(detector).verify(Frame(0, 0, object()), [row])[0]
        self.assertEqual(result.status, "verifier_failed")
        self.assertIn("RuntimeError", result.explanation)
        self.assertEqual(row.teacher.confidence, .44)

    def test_one_frame_call_and_candidate_cap_bound_verification_records(self):
        detector = FakeVerifier([prediction("person-net", "person", .9)])
        verifier = ConditionalVerifier(detector, maximum_candidates=2)
        rows = [candidate(track=str(i)) for i in range(5)]
        result = verifier.verify(Frame(0, 0, object()), rows)
        self.assertEqual(detector.calls, 1)
        self.assertEqual(len(result), 5)
        self.assertEqual([row.status for row in result[-3:]], ["skipped_candidate_cap"] * 3)

    def test_soft_budget_excess_is_reported_without_discarding_independent_result(self):
        detector = FakeVerifier([prediction("person-net", "person", .9)])
        verifier = ConditionalVerifier(detector, inference_budget_ms=.000001)
        result = verifier.verify(Frame(0, 0, object()), [candidate()])[0]
        self.assertEqual(result.status, "corroborated_box")
        self.assertTrue(result.budget_exceeded_after_call)
        self.assertIsNotNone(result.elapsed_ms)


if __name__ == "__main__":
    unittest.main()

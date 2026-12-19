import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import (CandidateEvidence, RoleIntelligenceConfig,
                                     TeacherIntelligence)
from classpulse.session import Session


ROOT = Path(__file__).resolve().parents[1]


def temporal(**kwargs):
    return TeacherIntelligence(config=RoleIntelligenceConfig(mode="temporal", **kwargs))


def ev(track="A", t: float = 0, confidence=.9, **kwargs):
    return CandidateEvidence(track, t, confidence, role_hint=1, **kwargs)


class RoleIntelligenceTests(unittest.TestCase):
    def test_role_profiles_preserve_baseline_and_experimental_settings_are_explicit(self):
        data = json.loads((ROOT / "configs/role_intelligence_profiles.json").read_text())
        baseline = RoleIntelligenceConfig(**data["profiles"]["baseline"])
        experimental = RoleIntelligenceConfig(**data["profiles"]["temporal_conservative"])
        self.assertEqual(data["defaults"]["baseline"], "baseline")
        self.assertEqual(baseline.mode, "baseline")
        self.assertEqual(experimental.mode, "temporal")
        self.assertEqual(experimental.evidence_bin_seconds, .5)
        self.assertEqual(experimental.release_contradiction_bins, 2)

    def test_single_high_confidence_observation_is_not_role_confirmation(self):
        engine = temporal()
        result = engine.update(0, [ev(t=0, confidence=.99)])
        self.assertIsNone(result.track_id)
        self.assertEqual(result.reason, "insufficient_teacher_evidence")
        self.assertEqual(result.evidence["A"]["raw_detector_confidence"], .99)

    def test_spatial_reliability_is_separate_from_raw_confidence_and_role_score(self):
        engine = temporal()
        result = None
        for t in (0, .5, 1):
            result = engine.update(t, [ev(t=t, spatial_reliability=.2)])
        assert result is not None
        self.assertIsNone(result.track_id)
        detail = result.evidence["A"]
        self.assertEqual(detail["raw_detector_confidence"], .9)
        self.assertEqual(detail["spatial_reliability"], .2)
        self.assertLess(detail["heuristic_role_score"], .43)

    def test_unreliable_track_continuity_cannot_confirm_role(self):
        engine = temporal()
        result = engine.update(0, [ev(t=0, continuity_reliable=False)])
        self.assertIsNone(result.track_id)
        self.assertEqual(result.reason, "unreliable_track_continuity")

    def test_correlated_high_rate_observations_in_one_time_bin_count_once(self):
        engine = temporal()
        results = [engine.update(t, [ev(t=t)]) for t in (0, .1, .2, .3, .4)]
        self.assertTrue(all(row.track_id is None for row in results))
        self.assertEqual(results[-1].evidence["A"]["positive_time_bins"], 1)

    def test_confirmation_delay_is_source_time_consistent_at_2_5_and_10_fps(self):
        confirmation_times = []
        for fps in (2, 5, 10):
            engine = temporal()
            selected_at = None
            for step in range(int(1.5 * fps) + 1):
                t = step / fps
                decision = engine.update(t, [ev(t=t)])
                if decision.track_id:
                    selected_at = t
                    break
            confirmation_times.append(selected_at)
        self.assertEqual(confirmation_times, [1.0, 1.0, 1.0])

    def test_irregular_and_skipped_observations_use_source_time_bins(self):
        engine = temporal()
        result = None
        for t in (0, .3, .9, 1.4):
            result = engine.update(t, [ev(t=t)])
        assert result is not None
        self.assertEqual(result.track_id, "A")
        self.assertAlmostEqual(result.evidence["A"]["positive_span_seconds"], 1.4)

    def test_stable_teacher_sequence_matches_legacy_confirmation_time(self):
        legacy = TeacherIntelligence(window_seconds=8, minimum_confidence=.43,
                                     ambiguity_margin=.10, continuity_bonus=.06, minimum_samples=3)
        upgraded = temporal()
        legacy_at = temporal_at = None
        for t in (0, .5, 1):
            if legacy.update(t, [ev(t=t)]).track_id:
                legacy_at = t
            if upgraded.update(t, [ev(t=t)]).track_id:
                temporal_at = t
        self.assertEqual((legacy_at, temporal_at), (1, 1))

    def test_isolated_high_confidence_false_positive_does_not_confirm(self):
        engine = temporal()
        self.assertIsNone(engine.update(0, [ev(t=0, confidence=.99)]).track_id)
        self.assertIsNone(engine.update(.5, []).track_id)
        self.assertIsNone(engine.update(1, []).track_id)

    def test_persistent_low_confidence_evidence_is_contradictory_not_accumulated(self):
        engine = temporal()
        decision = engine.update(0, [ev(t=0, confidence=.2, contradictory=True)])
        self.assertEqual(decision.status, "candidate_rejected")
        decision = engine.update(2, [ev(t=2, confidence=.2, contradictory=True)])
        self.assertEqual(decision.status, "candidate_rejected")
        self.assertEqual(decision.reason, "contradictory_observation")

    def test_contradictory_evidence_releases_confirmed_role_without_absence_claim(self):
        engine = temporal()
        decision = None
        for t in (0, .5, 1):
            decision = engine.update(t, [ev(t=t)])
        assert decision is not None
        self.assertEqual(decision.track_id, "A")
        first = engine.update(1.5, [ev(t=1.5, confidence=.2, contradictory=True)])
        self.assertEqual(first.status, "temporarily_uncertain")
        second = engine.update(2, [ev(t=2, confidence=.2, contradictory=True)])
        self.assertEqual(second.status, "disputed_role")
        self.assertIsNone(second.track_id)

    def test_competing_confirmed_candidates_are_preserved_without_arbitrary_pick(self):
        engine = temporal()
        result = None
        for t in (0, .5, 1):
            result = engine.update(t, [ev("A", t), ev("B", t)])
        assert result is not None
        self.assertIsNone(result.track_id)
        self.assertEqual(result.reason, "competing_candidates")
        self.assertEqual(set(result.evidence), {"A", "B"})

    def test_alternating_candidate_confidence_does_not_break_competition_tie(self):
        engine = temporal()
        result = None
        for index, t in enumerate((0, .5, 1)):
            result = engine.update(t, [ev("A", t, (.9, .8, .7)[index]),
                                       ev("B", t, (.7, .8, .9)[index])])
        assert result is not None
        self.assertEqual(result.reason, "competing_candidates")
        self.assertIsNone(result.track_id)

    def test_missing_observations_do_not_count_as_negative_but_freshness_expires(self):
        engine = temporal()
        result = None
        for t in (0, .5, 1):
            result = engine.update(t, [ev(t=t)])
        assert result is not None
        self.assertEqual(result.track_id, "A")
        missing = engine.update(1.5, [])
        self.assertEqual(missing.reason, "missing_candidate_observation")
        expired = engine.update(4, [])
        self.assertEqual(expired.status, "role_evidence_expired")
        self.assertEqual(expired.reason, "role_confirmation_expired")

    def test_stale_history_cannot_instantly_reconfirm_same_track(self):
        legacy = TeacherIntelligence(minimum_samples=3)
        experimental = temporal()
        for t in (0, .5, 1):
            legacy.update(t, [ev(t=t)])
            experimental.update(t, [ev(t=t)])
        self.assertEqual(legacy.update(4, [ev(t=4)]).track_id, "A")
        resumed = experimental.update(4, [ev(t=4)])
        self.assertIsNone(resumed.track_id)
        self.assertEqual(resumed.reason, "insufficient_teacher_evidence")

    def test_identical_teacher_and_student_observations_are_not_separable(self):
        outputs = []
        for _subject_label in ("teacher", "student"):
            for engine in (TeacherIntelligence(minimum_confidence=.43, minimum_samples=3), temporal()):
                result = None
                for t in (0, .5, 1):
                    result = engine.update(t, [ev(t=t, confidence=.95)])
                assert result is not None
                outputs.append((result.track_id, result.confidence, result.status))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[2], outputs[3])

    def test_new_track_does_not_inherit_confirmed_role_evidence(self):
        engine = temporal()
        result = None
        for t in (0, .5, 1):
            result = engine.update(t, [ev("teacher-track", t)])
        assert result is not None
        self.assertEqual(result.track_id, "teacher-track")
        resumed = engine.update(1.5, [ev("fragment-track", 1.5)])
        self.assertIsNone(resumed.track_id)
        self.assertEqual(resumed.evidence["fragment-track"]["positive_time_bins"], 1)

    def test_session_exposes_reasoned_role_diagnostics_and_uncertain_intervals(self):
        times = (0, .5, 1, 1.5, 2)
        scores = (.95, .95, .95, .2, .2)
        rows = {i: [Prediction(i, t, (20, 10, 50, 90), "fixture", "1", "teacher", score, "synthetic")]
                for i, (t, score) in enumerate(zip(times, scores))}
        with TemporaryDirectory() as directory:
            session = Session(Path(directory), 2.5, .5, Fusion(SyntheticDetector(rows)),
                              role_intelligence_config=RoleIntelligenceConfig(mode="temporal"))
            result = session.run(Frame(i, t, SimpleNamespace(shape=(100, 100, 3)))
                                 for i, t in enumerate(times))
            role_events = session.ledger.events(session.id)
        self.assertEqual(result["role_decision"]["status"], "disputed_role")
        self.assertEqual(result["role_decision"]["reason"], "contradictory_observations")
        self.assertEqual(result["role_decision"]["candidates"]["T0001"]["raw_detector_confidence"], .2)
        self.assertEqual((result["first_teacher_observation"], result["role_confirmed_at"]), (0, 1))
        role_event = next(event for event in role_events
                          if event["event_type"] == "role_confirmed")
        self.assertEqual((role_event["source_timestamp"], role_event["confirmation_timestamp"]), (0, 1))
        self.assertTrue(any(row["state"] == "unknown" for row in result["intervals"]))
        self.assertNotIn("absence", [event["event_type"] for event in role_events])


if __name__ == "__main__":
    unittest.main()

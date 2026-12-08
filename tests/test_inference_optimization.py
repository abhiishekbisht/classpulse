import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from classpulse.detectors import Frame, LocalDetector, ModelSpec, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.inference_config import InferenceProfile, load_profiles
from classpulse.infer import diagnostic_candidates, recorded_frames
from classpulse.performance import PerformanceRecorder
from classpulse.session import Session


ROOT = Path(__file__).resolve().parents[1]


def teacher(frame, confidence, box=(0, 0, 10, 10)):
    return Prediction(frame, float(frame), box, "fixture", "1", "teacher", confidence, "synthetic")


class InferenceOptimizationTests(unittest.TestCase):
    def test_local_detector_releases_loaded_backend(self):
        with TemporaryDirectory() as tmp:
            checkpoint=Path(tmp)/'teacher.pt'; checkpoint.touch()
            model=Mock(names={0:'teacher'})
            detector=LocalDetector(ModelSpec('fixture','1','ultralytics',checkpoint,'teacher'),
                                   .449,'cpu',loader=lambda _:model)
            detector._load()
            self.assertIs(detector.model,model)
            detector.close()
            self.assertIsNone(detector.model)

    def test_profile_matrix_is_small_explicit_validated_and_fingerprinted(self):
        baseline, profiles = load_profiles(ROOT / "configs" / "inference_profiles.json")
        self.assertEqual(baseline, "baseline")
        self.assertEqual(set(profiles), {"baseline", "cand_020", "cand_030", "img_800", "img_960",
                                         "nms_050", "nms_060", "fps_5", "fps_10"})
        self.assertEqual((profiles[baseline].image_size, profiles[baseline].role_confirmation_confidence,
                          profiles[baseline].nms_iou, profiles[baseline].sampling_fps), (640, .449, .7, 2))
        self.assertEqual(profiles[baseline].fingerprint(), profiles[baseline].fingerprint())
        with self.assertRaises(ValueError):
            InferenceProfile("bad", 704, .1, .449, .7, 2)
        with self.assertRaises(ValueError):
            InferenceProfile("bad", 640, .1, .449, .4, 2)

    def test_candidates_keep_original_confidence_and_role_boundary(self):
        raw = [teacher(1, .42, (0, 0, 10, 10)), teacher(1, .449, (20, 0, 30, 10))]
        fusion = Fusion(SyntheticDetector({1: raw}), nms=None, role_confirmation_confidence=.449)
        result = fusion.predict(Frame(1, 1, SimpleNamespace(shape=(100, 100, 3))))
        self.assertEqual([row.teacher.confidence for row in result], [.449, .42])
        self.assertEqual([row.role_eligible for row in result], [True, False])

    def test_multiple_teacher_candidates_survive_diagnostic_without_role_selection(self):
        rows = [teacher(0, .8, (0, 0, 10, 10)), teacher(0, .7, (20, 0, 30, 10))]
        fusion = Fusion(SyntheticDetector({0: rows}), nms=None, role_confirmation_confidence=.449)
        outputs = list(diagnostic_candidates([Frame(0, 0, SimpleNamespace(shape=(40, 40, 3)))], fusion))
        self.assertEqual(outputs[0]["candidate_count"], 2)
        self.assertEqual(outputs[0]["role_selection"], "not_applied")
        self.assertEqual([r["teacher"]["raw_confidence"] for r in outputs[0]["teacher_candidates"]], [.8, .7])

    def test_low_candidate_does_not_become_confirmed_role_or_presence(self):
        with TemporaryDirectory() as tmp:
            image = SimpleNamespace(shape=(100, 100, 3))
            script = SyntheticDetector({i: [teacher(i, .42)] for i in range(3)})
            fusion = Fusion(script, nms=None, role_confirmation_confidence=.4)
            result = Session(Path(tmp), 4, 1, fusion,
                             role_confirmation_threshold=.449).run(
                                 Frame(i, i, image) for i in range(4))
            self.assertIsNone(result["role_confirmed_at"])
            self.assertEqual(result["totals"]["present"], 0)
            self.assertEqual(result["performance"]["candidate_detections"], 3)

    def test_local_detector_passes_low_floor_and_preserves_original_xyxy(self):
        with TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "model.pt"
            checkpoint.touch()
            boxes = SimpleNamespace(cls=SimpleNamespace(tolist=lambda: [0]),
                                    conf=SimpleNamespace(tolist=lambda: [.42]),
                                    xyxy=SimpleNamespace(tolist=lambda: [[8., 12., 38., 52.]]))
            result = SimpleNamespace(boxes=boxes, speed={"preprocess": 2.0, "inference": 3.0, "postprocess": 1.0})
            model = Mock(names={0: "teacher"})
            model.predict.return_value = [result]
            model.predictor = SimpleNamespace(device="mps:0")
            detector = LocalDetector(ModelSpec("fixture", "1", "ultralytics", checkpoint, "teacher"),
                                     .449, "mps", loader=lambda _: model,
                                     candidate_threshold=.10, resolution=800, nms_iou=.6)
            rows = detector.predict(Frame(0, 0, SimpleNamespace(shape=(100, 100, 3))))
            self.assertEqual(rows[0].confidence, .42)
            self.assertEqual(rows[0].box, (8., 12., 38., 52.))
            self.assertEqual(detector.actual_device, "mps:0")
            self.assertEqual(detector.last_timing["inference_ms"], 3.0)
            self.assertEqual(model.predict.call_args.kwargs["conf"], .10)
            self.assertEqual(model.predict.call_args.kwargs["iou"], .6)
            self.assertEqual(model.predict.call_args.kwargs["imgsz"], 800)

    def test_recorded_sampler_preserves_irregular_timestamps_and_skips(self):
        class Capture:
            def __init__(self):
                self.index = 0
            def read(self):
                if self.index >= 11:
                    return False, None
                self.index += 1
                return True, SimpleNamespace(shape=(10, 10, 3))
            def get(self, _):
                # Source clock has an irregular jump at source frame 5.
                return [0, 100, 200, 300, 400, 750, 850, 950, 1050, 1150, 1250][self.index - 1]
        cv = SimpleNamespace(CAP_PROP_POS_MSEC=0)
        session = SimpleNamespace(cancel=SimpleNamespace(is_set=lambda: False),
                                  policy=SimpleNamespace(duration=2), source_end=None)
        frames = list(recorded_frames(Capture(), cv, 10, 5, session))
        self.assertEqual([f.identifier for f in frames], [0, 5, 10])
        self.assertEqual([round(f.timestamp, 2) for f in frames], [0, .75, 1.25])
        self.assertEqual([f.skipped_frames for f in frames], [0, 4, 4])
        self.assertTrue(all(f.decode_seconds >= 0 for f in frames))

    def test_clip_spanning_both_boundaries_uses_lecture_clock(self):
        timestamps = iter(range(0, 4000, 250))
        class Capture:
            def read(self):
                self.pts = next(timestamps, None)
                return self.pts is not None, object()
            def get(self, key):
                return self.pts
        cv = SimpleNamespace(CAP_PROP_POS_MSEC=0)
        session = SimpleNamespace(cancel=SimpleNamespace(is_set=lambda: False),
                                  policy=SimpleNamespace(duration=2), source_end=None)
        frames = list(recorded_frames(Capture(), cv, 4, 2, session, offset=-.75))
        self.assertEqual([(f.identifier, f.timestamp) for f in frames],
                         [(3, 0.0), (5, .5), (7, 1.0), (9, 1.5)])
        self.assertEqual(session.source_end, 2)

    def test_performance_measurement_is_bounded_and_labels_source(self):
        record = PerformanceRecorder(mode="recorded_neural", model_checksum="abc",
                                     configuration={"profile": "baseline", "requested_device": "mps"},
                                     sampling_period=.5, capacity=2)
        for i in range(3):
            record.add(timestamp=i * .5, total_ms=10 + i, decode_ms=1,
                       preprocessing_ms=2, inference_ms=5, postprocessing_ms=1,
                       candidate_count=2, retained_count=1, observed=i != 1,
                       skipped_frames=4 if i else 0)
        result = record.snapshot(actual_device="mps:0")
        self.assertEqual(result["measurement_mode"], "recorded_neural")
        self.assertEqual(result["actual_device"], "mps:0")
        self.assertEqual(result["device_status"], "match")
        self.assertEqual(result["model_checksum"], "abc")
        self.assertEqual(result["frames_processed"], 3)
        self.assertEqual(result["latency_window_frames"], 2)
        self.assertEqual(result["total_processing_latency_ms"], 33)
        self.assertEqual(result["pipeline_overhead_latency_ms"], 9)
        self.assertEqual(result["candidate_detections"], 6)
        self.assertAlmostEqual(result["observation_coverage"], 2 / 3)
        self.assertEqual(result["skipped_frames"], 8)
        self.assertIsNotNone(result["p95_total_latency_ms"])


if __name__ == "__main__":
    unittest.main()

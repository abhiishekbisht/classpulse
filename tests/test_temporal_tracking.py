import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.session import Session
from classpulse.tracking import Detection, TrackManager, TrackingConfig


def box(center):
    return (center - 10, 10, center + 10, 50)


class TemporalTrackingTests(unittest.TestCase):
    def test_tracking_profiles_are_validated_and_vary_one_factor(self):
        import json
        root = Path(__file__).resolve().parents[1]
        data = json.loads((root / "configs/tracking_profiles.json").read_text())
        baseline = data["profiles"]["baseline"]
        for key, profile in data["profiles"].items():
            self.assertEqual(set(profile), set(baseline), key)
            TrackingConfig(**profile)
        self.assertEqual(data["profiles"]["lost_4s"]["lost_track_retention_seconds"], 4)
        self.assertEqual(data["profiles"]["lost_12s"]["lost_track_retention_seconds"], 12)
        self.assertEqual(data["profiles"]["iou_030"]["association_iou"], .30)
        self.assertEqual(data["profiles"]["iou_045"]["association_iou"], .45)

    def test_invalid_tracking_threshold_order_is_rejected(self):
        with self.assertRaises(ValueError):
            TrackingConfig(low_confidence_threshold=.5, high_confidence_threshold=.4)

    def test_reacquisition_uses_elapsed_time_at_two_five_and_ten_fps(self):
        for fps in (2, 5, 10):
            with self.subTest(fps=fps):
                manager = TrackManager(config=TrackingConfig(lost_track_retention_seconds=1.0))
                first, = manager.update([Detection(0, box(40), .9)], timestamp=0)
                manager.update([], timestamp=1 / fps)
                resumed, = manager.update([Detection(2 / fps, box(40), .9)], timestamp=2 / fps)
                self.assertNotEqual(resumed.track_id, first.track_id)
                self.assertEqual(resumed.transition, "fragment")
                self.assertIsNone(resumed.parent_id)  # stationary gap is not motion proof

    def test_expired_track_is_removed_by_source_time(self):
        manager = TrackManager(config=TrackingConfig(lost_track_retention_seconds=1.0))
        manager.update([Detection(0, box(40), .9)], timestamp=0)
        manager.update([], timestamp=1.1)
        self.assertEqual(manager.tracks, {})

    def test_track_history_and_active_track_memory_are_bounded(self):
        config = TrackingConfig(max_track_history=2, max_active_tracks=1, association_iou=.1)
        manager = TrackManager(config=config)
        for timestamp in (0, 1, 2):
            manager.update([Detection(timestamp, box(40), .9)], timestamp=timestamp)
        active, = manager.tracks.values()
        self.assertEqual(len(active.observations), 2)
        rows = manager.update([Detection(3, box(40), .9), Detection(3, box(90), .9)], timestamp=3)
        self.assertEqual(len(manager.tracks), 1)
        self.assertTrue(rows[1].ambiguous)
        self.assertEqual(rows[1].transition, "capacity_limited")

    def test_below_new_track_floor_is_unconfirmed_and_not_retained(self):
        manager = TrackManager(config=TrackingConfig(low_confidence_threshold=.10,
                                                     new_track_threshold=.20))
        candidate, = manager.update([Detection(0, box(40), .15)], timestamp=0)
        self.assertTrue(candidate.ambiguous)
        self.assertEqual(candidate.transition, "below_track_threshold")
        self.assertEqual(manager.tracks, {})

    def test_irregular_sample_gap_inside_interrupt_threshold_does_not_reset_track(self):
        rows = {}
        for index, timestamp in enumerate((0, .5, 1.5, 2, 2.5)):
            rows[index] = [Prediction(index, timestamp, box(44), "fixture", "1", "teacher", .95, "synthetic")]
        with TemporaryDirectory() as directory:
            image = SimpleNamespace(shape=(100, 100, 3))
            session = Session(Path(directory), 4, .5, Fusion(SyntheticDetector(rows)))
            result = session.run(Frame(i, t, image) for i, t in enumerate((0, .5, 1.5, 2, 2.5)))
        self.assertEqual(result["role_confirmed_at"], 1.5)

    def test_long_camera_interruption_resets_continuity_and_leaves_gap_unknown(self):
        times = (0, .5, 4, 4.5, 5)
        rows = {i: [Prediction(i, t, box(44), "fixture", "1", "teacher", .95, "synthetic")]
                for i, t in enumerate(times)}
        with TemporaryDirectory() as directory:
            image = SimpleNamespace(shape=(100, 100, 3))
            session = Session(Path(directory), 6, .5, Fusion(SyntheticDetector(rows)))
            result = session.run(Frame(i, t, image) for i, t in enumerate(times))
        self.assertEqual(result["role_confirmed_at"], 5)
        self.assertTrue(any(interval["state"] == "no_data" and interval["start"] <= 1
                            and interval["end"] >= 3.5 for interval in result["intervals"]))


if __name__ == "__main__":
    unittest.main()

"""M3.5 regression checks for the application/CLI baseline mismatch fix."""
import json
from pathlib import Path
import unittest
from classpulse.monitor import Monitor

ROOT = Path(__file__).resolve().parents[1]


class M35ConfigurationTests(unittest.TestCase):
    def test_application_recording_uses_shared_cli_baseline_profiles(self):
        profile, tracking_id, tracking, role_id, role, device = Monitor.recorded_baseline(ROOT)
        self.assertEqual(profile.identifier, 'baseline')
        self.assertEqual((profile.candidate_confidence, profile.role_confirmation_confidence,
                          profile.image_size, profile.nms_iou, profile.sampling_fps),
                         (.10, .449, 640, .70, 2))
        self.assertEqual(tracking_id, 'baseline')
        self.assertEqual(tracking.high_confidence_threshold, .449)
        self.assertEqual(role_id, 'baseline')
        self.assertEqual(role.mode, 'baseline')
        self.assertEqual(device, 'mps')
        selected = json.loads((ROOT/'configs/selected-model.json').read_text())
        self.assertEqual(selected['version'], 'teacher_yolo11n_E02_recovered_v1')
        self.assertEqual(selected['sha256'],
                         '2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515')


if __name__ == '__main__':
    unittest.main()

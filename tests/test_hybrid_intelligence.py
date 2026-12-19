"""Tests for ClassPulse Hybrid Model & Rule-Based Intelligence modules."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np

from classpulse.annotator import ClassroomVideoAnnotator, FrameAnnotationState, annotate_video_from_states
from classpulse.calibration import CameraCalibration
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.posture import PostureEstimator
from classpulse.tracking import Detection, UltralyticsByteTrackAdapter
from ml.hybrid_experiments import run_all_experiments


class HybridIntelligenceTests(unittest.TestCase):
    def test_real_ultralytics_bytetrack_assigns_consistent_ids(self):
        bt = UltralyticsByteTrackAdapter(track_high_thresh=0.449, track_low_thresh=0.10)
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        d1 = bt.update([Detection(0.0, (100.0, 80.0, 180.0, 280.0), 0.90)], image=img)
        d2 = bt.update([Detection(0.5, (104.0, 82.0, 184.0, 282.0), 0.25)], image=img)  # low-conf Stage 2 match
        self.assertTrue(str(d1[0].backend_track_id).startswith("bt-"))
        self.assertEqual(d1[0].backend_track_id, d2[0].backend_track_id)

    def test_posture_estimator_supports_geometry_and_optional_keypoints(self):
        est = PostureEstimator()
        stand = est.estimate("T1", 0.0, (100.0, 40.0, 180.0, 280.0), 640, 480)
        self.assertEqual(stand.posture_label, "standing")
        self.assertFalse(stand.calibrated_probability)

        seated = est.estimate("T2", 0.0, (200.0, 260.0, 320.0, 370.0), 640, 480)
        self.assertEqual(seated.posture_label, "seated_or_compact")

        # 17 COCO keypoints with upright torso and raised right wrist
        kps = [[0.0, 0.0, 0.0] for _ in range(17)]
        kps[5] = [120.0, 100.0, 0.9]; kps[6] = [160.0, 100.0, 0.9]   # shoulders
        kps[9] = [110.0, 95.0, 0.9];  kps[10] = [180.0, 65.0, 0.9]   # raised wrist
        kps[11] = [125.0, 200.0, 0.9]; kps[12] = [155.0, 200.0, 0.9] # hips
        kps[15] = [125.0, 400.0, 0.9]; kps[16] = [155.0, 400.0, 0.9] # ankles
        kp_est = est.estimate("T3", 0.0, (100.0, 60.0, 190.0, 410.0), 640, 480, keypoints=kps)
        self.assertEqual(kp_est.method, "pose_keypoints")
        self.assertGreater(kp_est.upper_body_activity, 0.7)

    def test_explainable_factor_breakdown_explicitly_non_calibrated(self):
        intel = TeacherIntelligence(config=RoleIntelligenceConfig(mode="baseline"))
        ev = CandidateEvidence(
            track_id="T0001",
            timestamp=0.0,
            detector_confidence=0.90,
            teaching_zone=True,
            at_front_of_room=True,
            role_hint=0.5,
            posture_hint=0.8,
            posture_label="standing",
            dwell_seconds=4.5,
        )
        dec = intel.update(0.0, [ev])
        breakdown = dec.evidence["T0001"]["factor_breakdown"]
        self.assertFalse(breakdown["calibrated_probability"])
        self.assertEqual(breakdown["posture_label"], "standing")
        self.assertEqual(breakdown["dwell_seconds"], 4.5)
        self.assertGreater(breakdown["teaching_zone_term"], 0.0)

    def test_continuous_annotator_renders_playable_h264_mp4_and_clears_no_data(self):
        geom = CameraCalibration.from_dict({
            "teaching_zone": [[0.05, 0.1], [0.55, 0.1], [0.55, 0.9], [0.05, 0.9]],
            "seating_zone": [[0.6, 0.2], [0.95, 0.2], [0.95, 0.9], [0.6, 0.9]],
            "entrance_exit_line": {"start": [0.58, 0.15], "end": [0.58, 0.85]},
        })
        with TemporaryDirectory() as td:
            root = Path(td)
            inp = root / "in.mp4"
            out = root / "out_annotated.mp4"
            w = cv2.VideoWriter(str(inp), cv2.VideoWriter.fourcc(*"mp4v"), 5.0, (640, 480))
            for _ in range(10):
                w.write(np.full((480, 640, 3), (30, 40, 48), dtype=np.uint8))
            w.release()

            states = [
                FrameAnnotationState(
                    timestamp=0.4,
                    raw_present="YES",
                    highest_confidence=0.92,
                    confidence_color="green",
                    camera_health="healthy",
                    role_confirmed=True,
                    confirmed_track_id="T0001",
                    start_status="Started on time",
                    presence_ratio=0.5,
                    criterion="PENDING / UNCERTAIN",
                    detections=[{
                        "box_xyxy": [100, 80, 220, 340],
                        "confidence": 0.92,
                        "confidence_percent": 92.0,
                        "track_id": "T0001",
                        "role_confirmed": True,
                        "posture_label": "standing",
                    }],
                    person_boxes=[(420.0, 150.0, 520.0, 380.0)],
                    intervals=[{"start": 0.0, "end": 1.0, "state": "present"}],
                    duration=2.0,
                ),
                FrameAnnotationState(timestamp=1.6, raw_present="N/A", camera_health="no_data", duration=2.0),
            ]
            meta = annotate_video_from_states(inp, out, states, geometry=geom, title="QA Classroom")
            self.assertEqual(meta["frames_written"], 10)
            self.assertTrue(out.is_file() and out.stat().st_size > 0)
            cap = cv2.VideoCapture(str(out))
            self.assertTrue(cap.isOpened())
            self.assertEqual(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), 10)
            cap.release()

    def test_experiments_a_through_f_harness_runs_cleanly_without_fabricating_metrics(self):
        geom = CameraCalibration.from_dict({
            "teaching_zone": [[0.0, 0.0], [0.5, 0.0], [0.5, 1.0], [0.0, 1.0]],
            "seating_zone": [[0.55, 0.0], [1.0, 0.0], [1.0, 1.0], [0.55, 1.0]],
        })
        frames = []
        for i in range(8):
            ts = i * 0.5
            if i < 5:
                # Teacher standing in teaching zone
                frames.append({
                    "timestamp": ts, "width": 640, "height": 480,
                    "teacher_boxes": [[80, 80, 180, 360]],
                    "teacher_predictions": [{"box": [80, 80, 180, 360], "confidence": 0.91}],
                    "person_predictions": [{"box": [80, 80, 180, 360], "confidence": 0.88}],
                    "conditions": ["seated_teacher" if i == 4 else "standing_teacher"],
                })
            else:
                # Student presenter / student-only negative with weak false candidate in seating zone
                frames.append({
                    "timestamp": ts, "width": 640, "height": 480,
                    "teacher_boxes": [],
                    "teacher_predictions": [{"box": [440, 200, 560, 330], "confidence": 0.48}],
                    "person_predictions": [{"box": [440, 200, 560, 330], "confidence": 0.85}],
                    "conditions": ["student_only", "student_presentation"],
                })
        dataset = {"split": "validation", "frames": frames, "lecture_truth": {"arrival_seconds": 0.0, "present_seconds": 2.5}}
        out = run_all_experiments(dataset, geometry=geom)
        self.assertEqual(set(out["experiments"].keys()), {"A", "B", "C", "D", "E", "F"})
        # Experiment D/E spatial contradiction suppresses the weak seating-zone student false positive compared to raw A
        self.assertLessEqual(out["experiments"]["E"]["false_teacher_confirmations"], out["experiments"]["A"]["false_teacher_confirmations"])

    def test_authorized_cli_annotator_refuses_unapproved_and_exports_approved_mp4(self):
        import json
        import tempfile
        from classpulse.annotator import main as annotator_main
        from classpulse.recordings import RecordingError
        from tests.recording_fixtures import scheduled_fixture

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1) Unapproved / missing recording must be refused by RecordingCatalog.analysis
            with self.assertRaises(RecordingError):
                annotator_main([
                    "--root", str(root),
                    "--recording-id", "unauthorized_cctv.mp4",
                    "--output", str(root / "out.mp4"),
                ])

            # 2) Authorized & validated fixture exports H.264 MP4 + JSON summary
            _, ident, occ = scheduled_fixture(root)
            states_path = root / "states.json"
            states_path.write_text(json.dumps([
                {
                    "timestamp": 0.0,
                    "raw_present": "YES",
                    "highest_confidence": 0.92,
                    "confidence_color": "green",
                    "camera_health": "healthy",
                    "role_confirmed": True,
                    "confirmed_track_id": "T-1",
                    "start_status": "On time",
                    "presence_ratio": 1.0,
                    "criterion": "PROVISIONAL",
                    "detections": [{"bbox": [0.4, 0.2, 0.52, 0.72], "confidence": 0.92, "track_id": "T-1", "role_confirmed": True}],
                }
            ]), encoding="utf-8")
            out_mp4 = root / "annotated.mp4"
            summary_json = root / "annotated.json"
            assert isinstance(ident, str)
            occurrence_id = occ["lecture_id"]
            assert isinstance(occurrence_id, str)
            rc = annotator_main([
                "--root", str(root),
                "--recording-id", ident,
                "--occurrence-id", occurrence_id,
                "--states-json", str(states_path),
                "--output", str(out_mp4),
                "--summary-json", str(summary_json),
                "--max-seconds", "1.0",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out_mp4.exists() and out_mp4.stat().st_size > 1000)
            summary = json.loads(summary_json.read_text(encoding="utf-8"))
            self.assertEqual(summary["recording_id"], ident)
            self.assertGreater(summary["frames_written"], 0)

    def test_punctuality_policy_boundaries_and_75_percent_threshold(self):
        from classpulse.policy import Lecture, Policy, State

        pol = Policy(duration=1800.0, grace=300.0, attendance_deadline=900.0, end_grace=300.0, minimum_ratio=0.75)

        # 1. Exactly at 5-minute start grace boundary (300s) + 1350s (75.0%) presence -> YES
        l1 = Lecture(pol)
        l1.confirm_arrival(300.0, 300.0)
        l1.add(300.0, 1650.0, State.PRESENT)
        s1 = l1.snapshot(1800.0)
        self.assertEqual(s1["start_status"], "Started on time")
        self.assertEqual(s1["presence_ratio"], 0.75)
        self.assertEqual(s1["criterion"], "YES")

        # 2. 1349s (< 75%) + late arrival (305s) -> Late start, NO
        l2 = Lecture(pol)
        l2.confirm_arrival(305.0, 305.0)
        l2.add(0.0, 305.0, State.ABSENT)
        l2.add(305.0, 1654.0, State.PRESENT)
        l2.add(1654.0, 1800.0, State.ABSENT)
        s2 = l2.snapshot(1800.0)
        self.assertEqual(s2["start_status"], "Late start")
        self.assertEqual(s2["criterion"], "NO")

        # 3. Unknown / camera gap never counts as confirmed absence; 1800s denominator preserved
        l3 = Lecture(pol)
        l3.confirm_arrival(0.0, 0.0)
        l3.add(0.0, 900.0, State.PRESENT)
        l3.add(900.0, 1800.0, State.NO_DATA)
        s3 = l3.snapshot(1800.0)
        self.assertEqual(s3["duration"], 1800.0)
        self.assertEqual(s3["criterion"], "PENDING / UNCERTAIN")

    def test_experiment_g_retains_confirmed_teacher_moving_outside_zone_and_rejects_student(self):
        from ml.hybrid_experiments import run_experiment

        geom = CameraCalibration.from_dict({
            "teaching_zone": [[0.05, 0.15], [0.55, 0.15], [0.55, 0.95], [0.05, 0.95]],
            "seating_zone": [[0.60, 0.20], [0.95, 0.20], [0.95, 0.95], [0.60, 0.95]],
        })
        # Confirmed teacher smoothly walks into seating aisle -> G keeps role; student-only -> 0 FTC
        teacher_frames = []
        for i in range(10):
            x1 = 220 + i * 20
            box = [x1, 120, x1 + 80, 360]
            teacher_frames.append({
                "timestamp": i * 0.5, "width": 640, "height": 480,
                "teacher_boxes": [box],
                "teacher_predictions": [{"box": box, "confidence": 0.85}],
                "person_predictions": [{"box": box, "confidence": 0.92}],
            })
        rg = run_experiment({"split": "dev", "frames": teacher_frames}, experiment="G", threshold=0.35, geometry=geom)
        self.assertEqual(rg["selective_accuracy"], 1.0)
        self.assertGreaterEqual(rg["decision_coverage"], 0.85)

        student_frames = [
            {
                "timestamp": i * 0.5, "width": 640, "height": 480,
                "teacher_boxes": [],
                "teacher_predictions": [{"box": [440, 140, 520, 360], "confidence": 0.80}],
                "person_predictions": [{"box": [440, 140, 520, 360], "confidence": 0.92}],
            }
            for i in range(6)
        ]
        rs = run_experiment({"split": "dev", "frames": student_frames}, experiment="G", threshold=0.35, geometry=geom)
        self.assertEqual(rs["false_teacher_confirmations"], 0)

from pathlib import Path
import unittest

import cv2
import numpy as np
from fastapi.testclient import TestClient
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.detectors import Prediction
from classpulse import server
from classpulse.webcam import WebcamInferenceManager


class _FakeDetector:
    def __init__(self, preds_fn, device="mps"):
        self._fn = preds_fn
        self.actual_device = device

    def predict(self, frame):
        return self._fn(frame)


class WebcamPhase2BTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        server.webcam_manager.stop()

    def tearDown(self):
        server.webcam_manager.stop()

    def test_webcam_manager_tracks_candidates_never_confirms_teacher_and_resets_on_restart(self):
        mgr = WebcamInferenceManager(self.root)
        t_det = _FakeDetector(lambda f: [Prediction(f.identifier, f.timestamp, (100, 50, 220, 320), "E02", "1", "teacher", 0.91, "fake")])
        p_det = _FakeDetector(lambda f: [
            Prediction(f.identifier, f.timestamp, (100, 50, 220, 320), "yolo11n", "1", "person", 0.95, "fake"),
            Prediction(f.identifier, f.timestamp, (350, 80, 460, 330), "yolo11n", "1", "person", 0.92, "fake"),
        ])
        mgr.start(device="mps", camera_label="TestCam", teacher_detector=t_det, person_detector=p_det)
        img = np.zeros((360, 640, 3), dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", img)
        self.assertTrue(ok)

        res1 = mgr.process_jpeg_bytes(buf.tobytes(), client_ts=0.2, seq=1)
        self.assertFalse(res1["dropped"])
        self.assertEqual(res1["person_count"], 2)
        self.assertEqual(res1["candidate_count"], 1)
        self.assertEqual(res1["role_state"], "candidate_uncertain")
        # Bare webcam must never claim confirmed teacher without classroom context
        self.assertTrue(all(d["role_confirmed"] is False for d in res1["detections"]))
        kinds = {d["kind"] for d in res1["detections"]}
        self.assertEqual(kinds, {"teacher_candidate", "other_person"})

        # Bounded 1-slot drop when in_flight is True
        mgr._in_flight = True
        dropped = mgr.process_jpeg_bytes(buf.tobytes(), client_ts=0.4, seq=2)
        self.assertTrue(dropped["dropped"])
        self.assertEqual(dropped["status"]["dropped_frames"], 1)
        mgr._in_flight = False

        # Restart resets frame sequence and tracking
        mgr.stop()
        st2 = mgr.start(device="mps", camera_label="OtherCam", teacher_detector=t_det, person_detector=p_det)
        self.assertEqual(st2["frames_analyzed"], 0)
        self.assertEqual(st2["camera_label"], "OtherCam")

    def test_webcam_api_endpoints_and_single_worker_lock(self):
        self.addCleanup(clear_auth_overrides, server.app)
        client = make_authenticated_client(server.app)
        t_det = _FakeDetector(lambda f: [Prediction(f.identifier, f.timestamp, (80, 40, 200, 300), "E02", "1", "teacher", 0.88, "fake")])
        p_det = _FakeDetector(lambda f: [Prediction(f.identifier, f.timestamp, (80, 40, 200, 300), "yolo11n", "1", "person", 0.94, "fake")])
        server.webcam_manager._teacher_detector = t_det
        server.webcam_manager._person_detector = p_det

        r_start = client.post("/api/webcam/start", json={"device": "mps", "camera_label": "Cam A"})
        self.assertEqual(r_start.status_code, 202, r_start.text)
        identifier = r_start.json()["session_id"]
        self.assertTrue(server.webcam_manager.active)

        # Single heavy worker lock: /api/monitor rejected with 409 while webcam active
        r_conflict = client.post("/api/monitor", json={"recording_id": "0" * 32, "device": "mps"})
        self.assertEqual(r_conflict.status_code, 409)

        img = np.zeros((360, 640, 3), dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", img)
        r_frame = client.post(f"/api/webcam/{identifier}/frame?client_ts=0.2&seq=1",
                              content=buf.tobytes(), headers={"Content-Type": "image/jpeg"})
        self.assertEqual(r_frame.status_code, 200)
        body = r_frame.json()
        self.assertEqual(body["candidate_count"], 1)
        self.assertFalse(body["detections"][0]["role_confirmed"])

        r_stop = client.post(f"/api/webcam/{identifier}/stop")
        self.assertEqual(r_stop.status_code, 200)
        self.assertEqual(r_stop.json()["lifecycle"], "COMPLETED")
        self.assertFalse(server.webcam_manager.active)
        self.assertEqual(client.get(f"/api/monitor/{identifier}/report").status_code, 200)

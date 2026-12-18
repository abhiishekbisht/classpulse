from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

import numpy as np
from fastapi.testclient import TestClient
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.detectors import Frame, Prediction
from classpulse.live_feed import LiveFeedManager, sanitize_stream_url, validate_stream_url
import classpulse.server as server


class _FakeTeacherDetector:
    actual_device = "mps"

    def predict(self, frame: Frame) -> list[Prediction]:
        return [Prediction(box=(40.0, 30.0, 140.0, 260.0), confidence=0.88, label="teacher", class_id=0,
                           frame_id=frame.identifier, timestamp=frame.timestamp,
                           model="fixture", version="1", provenance="test")]


class _FakePersonDetector:
    actual_device = "mps"

    def predict(self, frame: Frame) -> list[Prediction]:
        return [Prediction(box=(38.0, 28.0, 142.0, 264.0), confidence=0.91, label="person", class_id=0,
                           frame_id=frame.identifier, timestamp=frame.timestamp,
                           model="fixture", version="1", provenance="test")]


class _FakeCapture:
    def __init__(self, fail_after: int = 100) -> None:
        self.calls = 0
        self.fail_after = fail_after
        self.closed = False

    def isOpened(self) -> bool:
        return not self.closed

    def set(self, prop: int, val: float) -> bool:
        return True

    def grab(self) -> bool:
        return not self.closed

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self.closed:
            return False, None
        self.calls += 1
        if self.calls > self.fail_after:
            return False, None
        img = np.zeros((360, 640, 3), dtype=np.uint8)
        img[30:260, 40:140] = 180
        return True, img

    def release(self) -> None:
        self.closed = True


class LiveFeedPhase34Tests(unittest.TestCase):
    def test_sanitize_and_validate_stream_url_protects_credentials(self) -> None:
        sanitized = sanitize_stream_url("rtsp://admin:supersecret@192.168.1.50:8554/classroom?token=abc")
        self.assertEqual(sanitized, "rtsp://***@192.168.1.50:8554/classroom?token=abc")
        self.assertNotIn("admin", sanitized)
        self.assertNotIn("supersecret", sanitized)
        with self.assertRaises(ValueError):
            validate_stream_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            validate_stream_url("")

    def test_live_feed_connect_start_stop_and_no_data_on_interruption(self) -> None:
        from classpulse.repositories import StudioRepository
        from classpulse.webcam import WebcamInferenceManager

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "configs").mkdir(parents=True)
            (root / "private-data/runtime").mkdir(parents=True)
            (root / "configs/role_intelligence_profiles.json").write_text(
                (Path(__file__).resolve().parents[1] / "configs/role_intelligence_profiles.json").read_text(),
                encoding="utf-8",
            )

            engine = WebcamInferenceManager(root)
            engine._teacher_detector = _FakeTeacherDetector()
            engine._person_detector = _FakePersonDetector()
            mgr = LiveFeedManager(root, engine)

            sid = uuid.uuid4().hex
            cap = _FakeCapture(fail_after=3)
            with patch("classpulse.live_feed._open_capture", return_value=cap):
                st = mgr.connect("rtsp://operator:secret123@127.0.0.1:8554/classroom")
                self.assertEqual(st["connection_state"], "connected")
                self.assertEqual(st["sanitized_url"], "rtsp://***@127.0.0.1:8554/classroom")
                self.assertNotIn("secret123", json.dumps(st))

                started = mgr.start(sid)
                self.assertTrue(started["active"])

                time.sleep(0.9)
                snapshot = mgr.stop(sid)
                self.assertIsNotNone(snapshot)
                self.assertEqual(snapshot["lifecycle"], "COMPLETED")
                self.assertNotIn("secret123", json.dumps(snapshot))

            repo = StudioRepository()
            obs = repo.observations(sid)
            self.assertGreaterEqual(len(obs), 1)
            self.assertTrue(any(r["camera_health"] == "no_data" for r in obs))

            out_dir = root / "private-data/outputs" / sid
            self.assertTrue((out_dir / "report.json").is_file())
            self.assertTrue((out_dir / "observations.csv").is_file())
            self.assertTrue((out_dir / "report.pdf").is_file())
            self.assertNotIn("secret123", (out_dir / "report.json").read_text())

            disc = mgr.disconnect()
            self.assertEqual(disc["connection_state"], "disconnected")
            self.assertFalse(disc["active"])

    def test_live_feed_api_endpoints_and_worker_lock(self) -> None:
        from classpulse.webcam import WebcamInferenceManager

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "configs").mkdir(parents=True)
            (root / "private-data/runtime").mkdir(parents=True)
            (root / "configs/role_intelligence_profiles.json").write_text(
                (Path(__file__).resolve().parents[1] / "configs/role_intelligence_profiles.json").read_text(),
                encoding="utf-8",
            )
            (root / "configs/inference_profiles.json").write_text(
                (Path(__file__).resolve().parents[1] / "configs/inference_profiles.json").read_text(),
                encoding="utf-8",
            )

            orig_root = server.ROOT
            orig_live = server.live_feed
            orig_webcam = server.webcam
            try:
                server.ROOT = root
                server.webcam = WebcamInferenceManager(root)
                server.webcam._teacher_detector = _FakeTeacherDetector()
                server.webcam._person_detector = _FakePersonDetector()
                server.live_feed = LiveFeedManager(root, server.webcam)

                cap = _FakeCapture(fail_after=50)
                with patch("classpulse.live_feed._open_capture", return_value=cap):
                    self.addCleanup(clear_auth_overrides, server.app)
                    with make_authenticated_client(server.app) as client:
                        r_bad = client.post("/api/live-feed/connect", json={"stream_url": "file:///etc/passwd"})
                        self.assertEqual(r_bad.status_code, 422)

                        r_conn = client.post("/api/live-feed/connect", json={"stream_url": "rtsp://cam:pw@127.0.0.1:8554/classroom"})
                        self.assertEqual(r_conn.status_code, 200)
                        self.assertEqual(r_conn.json()["sanitized_url"], "rtsp://***@127.0.0.1:8554/classroom")

                        r_start = client.post("/api/live-feed/start", json={"mode": "live"})
                        self.assertEqual(r_start.status_code, 202)
                        sid = r_start.json()["session_id"]

                        # Webcam cannot start while live feed is active
                        r_conflict = client.post("/api/webcam/start", json={"camera_label": "cam"})
                        self.assertEqual(r_conflict.status_code, 409)

                        time.sleep(0.5)
                        r_stop = client.post(f"/api/live-feed/{sid}/stop")
                        self.assertEqual(r_stop.status_code, 200)
                        self.assertEqual(r_stop.json()["lifecycle"], "COMPLETED")

                        r_rep = client.get(f"/api/monitor/{sid}/report")
                        self.assertEqual(r_rep.status_code, 200)
                        self.assertEqual(client.get(f"/api/monitor/{sid}/report.csv").status_code, 200)
                        self.assertEqual(client.get(f"/api/monitor/{sid}/report.pdf").status_code, 200)

                        r_disc = client.post("/api/live-feed/disconnect")
                        self.assertEqual(r_disc.status_code, 200)
                        self.assertEqual(r_disc.json()["connection_state"], "disconnected")
            finally:
                server.ROOT = orig_root
                server.live_feed = orig_live
                server.webcam = orig_webcam

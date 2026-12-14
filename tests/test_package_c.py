"""Work Package C targeted API, UI asset, overlay, evaluation, and exam diagnostic tests."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np

from classpulse import server
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.exam_diagnostics import ExamDiagnosticRunner, SYNTHETIC_EXAM_FIXTURE
from classpulse.fusion import Fusion
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor
from classpulse.recordings import RecordingCatalog
from classpulse.session import Session


class PackageCTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for folder in ("configs", "web"):
            target = self.root / folder
            src = server.ROOT / folder
            import shutil
            shutil.copytree(src, target)
        self.catalog = RecordingCatalog(self.root)
        self.ledger = Ledger(self.catalog.runtime / "reports.sqlite3")
        self.monitor = Monitor(self.root)
        self.exam_runner = ExamDiagnosticRunner(self.root)
        for attr, value in {
            "ROOT": self.root,
            "monitor": self.monitor,
            "ledger": self.ledger,
            "exam_runner": self.exam_runner,
            "MIN_FREE_BYTES": 0,
        }.items():
            self.enterContext(patch.object(server, attr, value))
        self.client = self.enterContext(TestClient(server.app))

    def _grant(self, item: dict, **overrides):
        folder = self.root / "private-data" / "recording-authorizations"
        evidence = folder / "evidence" / "exam-receipt.txt"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_bytes(b"exam-diagnostic-receipt")
        now = datetime.now(timezone.utc)
        grant = {
            "recording_id": item["id"],
            "recording_sha256": item["checksum"],
            "permission_verified": True,
            "reviewed_by": "test-reviewer",
            "institution": "test-fixture",
            "recording_kind": "exam",
            "purposes": ["media_validation", "local_playback", "exam_diagnostics"],
            "valid_from": (now - timedelta(hours=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "evidence_file": evidence.name,
            "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        }
        grant.update(overrides)
        (folder / f"{item['id']}.json").write_text(json.dumps(grant))

    def test_redesigned_ui_assets_and_ten_views_are_served(self):
        studio_res = self.client.get("/")
        self.assertEqual(studio_res.status_code, 200)
        self.assertIn("ClassPulse Studio", studio_res.text)
        self.assertIn("monitor-start", studio_res.text)
        self.assertEqual(self.client.get("/static/tokens.css").status_code, 200)
        self.assertEqual(self.client.get("/static/studio.css").status_code, 200)
        self.assertEqual(self.client.get("/static/studio.js").status_code, 200)

        html_res = self.client.get("/legacy")
        self.assertEqual(html_res.status_code, 200)
        html = html_res.text
        for view_id in (
            "overview", "recordings", "live", "exam", "timetable",
            "reports", "history", "evaluation", "calibration", "settings",
        ):
            self.assertIn(f'id="{view_id}"', html)
            self.assertIn(f'data-view="{view_id}"', html)
        self.assertIn("monitor-start", html)
        self.assertEqual(self.client.get("/static/styles.css").status_code, 200)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(self.client.get("/static/secret.py").status_code, 404)

    def test_evaluation_endpoint_serves_real_selected_metrics_and_marks_field_pending(self):
        res = self.client.get("/api/evaluation")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["available"])
        self.assertEqual(data["selected_model"]["version"], "teacher_yolo11n_E02_recovered_v1")
        self.assertAlmostEqual(data["metrics"]["standard"]["map50"], 0.96891)
        self.assertAlmostEqual(data["metrics"]["operating_point"]["f1"], 0.94204)
        self.assertFalse(data["independent_field_evaluation"]["available"])

    def test_session_emits_timestamp_aligned_detections_and_clears_on_no_data_tail(self):
        img = np.zeros((96, 160, 3), dtype=np.uint8)
        teachers = {
            0: [Prediction(0, 0.0, (20.0, 10.0, 60.0, 50.0), "E02", "1", "teacher", 0.92, "synthetic")],
            1: [Prediction(1, 1.0, (22.0, 10.0, 62.0, 50.0), "E02", "1", "teacher", 0.88, "synthetic")],
        }
        snapshots = []
        session = Session(
            self.catalog.runtime,
            10.0,
            1.0,
            Fusion(SyntheticDetector(teachers), role_confirmation_confidence=0.449),
            role_confirmation_threshold=0.449,
            on_publish=lambda s: snapshots.append(s),
        )
        session.run(Frame(t, float(t), img, source_pts_seconds=float(t)) for t in range(2))
        sampled = [s for s in snapshots if s["frame"]["camera_health"] == "healthy"]
        self.assertEqual(sampled[0]["frame"]["frame_width"], 160)
        self.assertEqual(sampled[0]["frame"]["frame_height"], 96)
        self.assertEqual(sampled[0]["frame"]["source_video_seconds"], 0.0)
        self.assertEqual(len(sampled[0]["frame"]["detections"]), 1)
        self.assertEqual(sampled[0]["frame"]["detections"][0]["confidence_color"], "green")

        # Tail [2, 10) is no_data -> detections MUST be cleared (no stale overlay).
        final = snapshots[-1]
        self.assertEqual(final["frame"]["camera_health"], "no_data")
        self.assertEqual(final["frame"]["detections"], [])
        self.assertGreaterEqual(len(final["recent_frames"]), 2)
        self.assertEqual(final["recent_frames"][0]["frame_width"], 160)
        self.assertEqual(final["recent_frames"][0]["frame_height"], 96)
        self.assertEqual(final["recent_frames"][0]["detections"][0]["box_xyxy"], [20.0, 10.0, 60.0, 50.0])

    def test_exam_diagnostic_multi_candidate_workflow_and_report_isolation(self):
        opts = self.client.get("/api/exam-diagnostics/options").json()
        self.assertEqual(opts["fixture"], SYNTHETIC_EXAM_FIXTURE)

        start = self.client.post("/api/exam-diagnostics", json={"source": SYNTHETIC_EXAM_FIXTURE, "sample_fps": 1.0})
        self.assertEqual(start.status_code, 202)
        diag_id = start.json()["diagnostic_id"]
        self.exam_runner.worker.join(5)

        status = self.client.get("/api/exam-diagnostics").json()
        self.assertEqual(status["lifecycle"], "COMPLETED")
        self.assertFalse(status["lecture_reports_generated"])
        self.assertEqual(status["summary"]["max_candidates"], 2)
        self.assertEqual(status["summary"]["unique_anonymous_tracks"], 2)
        self.assertGreater(status["summary"]["multi_candidate_frames"], 0)

        # No lecture punctuality reports or sessions created in reports.sqlite3.
        self.assertEqual(self.client.get("/api/history").json(), [])

        # Export JSON & CSV
        json_exp = self.client.get(f"/api/exam-diagnostics/{diag_id}/export?format=json")
        self.assertEqual(json_exp.status_code, 200)
        self.assertEqual(len(json_exp.json()["full_timeline"]), 20)
        csv_exp = self.client.get(f"/api/exam-diagnostics/{diag_id}/export?format=csv")
        self.assertEqual(csv_exp.status_code, 200)
        self.assertIn("candidate_count", csv_exp.text)

    def test_exam_diagnostic_authorization_boundaries(self):
        gen = self.catalog.generate_blank()
        with self.catalog.connect() as db:
            gen_path = Path(db.execute("SELECT path FROM recordings WHERE id=?", (gen["id"],)).fetchone()[0])

        # Generated fixture can run both playback & exam diagnostics when validated.
        self.assertEqual(self.client.post(f"/api/recordings/{gen['id']}/validate").status_code, 200)
        self.assertTrue(self.client.get(f"/api/recordings/{gen['id']}").json()["can_diagnose_exam"])

        # Institutional upload with lecture-only grant CANNOT run exam diagnostics (403).
        up = self.client.post(
            "/api/recordings/upload",
            files={"file": ("exam.mp4", gen_path.read_bytes(), "video/mp4")},
        ).json()["recording"]
        self._grant(up, recording_kind="lecture", purposes=["media_validation", "lecture_analysis"])
        self.assertEqual(self.client.post(f"/api/recordings/{up['id']}/validate").status_code, 200)
        self.assertFalse(self.client.get(f"/api/recordings/{up['id']}").json()["can_diagnose_exam"])
        self.assertEqual(self.client.post("/api/exam-diagnostics", json={"recording_id": up["id"]}).status_code, 403)

        # Institutional upload with exam_diagnostics grant CAN diagnose exam, CANNOT run lecture monitor (403).
        self._grant(up, recording_kind="exam", purposes=["media_validation", "local_playback", "exam_diagnostics"])
        info = self.client.get(f"/api/recordings/{up['id']}").json()
        self.assertTrue(info["can_diagnose_exam"])
        self.assertFalse(info["can_analyze"])

    def test_upload_origin_allows_matching_loopback_port_and_rejects_foreign_origin(self):
        gen_res = self.client.post("/api/recordings/generate-blank")
        self.assertEqual(gen_res.status_code, 200)
        gen = gen_res.json()["recording"]
        self.assertEqual(gen["ingestion_source"], "application_generated_test")
        with self.catalog.connect() as db:
            payload = Path(db.execute("SELECT path FROM recordings WHERE id=?", (gen["id"],)).fetchone()[0]).read_bytes()

        ok = self.client.post(
            "/api/recordings/upload",
            files={"file": ("same_port.mp4", payload, "video/mp4")},
            headers={"Host": "127.0.0.1:8012", "Origin": "http://127.0.0.1:8012"},
        )
        self.assertEqual(ok.status_code, 200)

        for bad_origin in ("https://evil.example", "http://127.0.0.1:9999"):
            bad = self.client.post(
                "/api/recordings/upload",
                files={"file": ("bad_origin.mp4", payload, "video/mp4")},
                headers={"Host": "127.0.0.1:8012", "Origin": bad_origin},
            )
            self.assertEqual(bad.status_code, 403)

    def test_timetable_put_allows_appending_new_occurrence_when_existing_offset_canonicalizes(self):
        from classpulse.occurrences import save_rows
        row1 = {
            "lecture_id": "OCC-1",
            "date": "2026-12-08",
            "timezone": "Asia/Kolkata",
            "period": "1",
            "room": "Room 204",
            "classroom_id": "Room 204",
            "teacher": "Faculty A",
            "subject": "CV",
            "monitoring_mode": "recorded_neural",
            "start": "09:00",
            "end": "09:30",
            "source": "a" * 32,
            "capture_offset_seconds": 0,
        }
        save_rows(self.root, [row1])
        row2 = {**row1, "lecture_id": "OCC-2", "period": "2", "start": "10:00", "end": "10:30"}
        res = self.client.put("/api/timetable", json=[row1, row2])
        self.assertEqual(res.status_code, 200)
        mutated = {**row1, "teacher": "Faculty B"}
        bad = self.client.put("/api/timetable", json=[mutated, row2])
        self.assertEqual(bad.status_code, 422)

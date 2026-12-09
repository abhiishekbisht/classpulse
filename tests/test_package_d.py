"""Work Package D targeted reliability, disk-backed seeking, metrics, and provenance tests."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np

from classpulse import server
from classpulse.detection_store import DetectionStore
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.evaluation import evaluate
from classpulse.exam_diagnostics import ExamDiagnosticRunner
from classpulse.fusion import Fusion
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor
from classpulse.performance import PerformanceRecorder
from classpulse.recordings import RecordingCatalog, RecordingError, UploadCoordinator
from classpulse.reporting import build_official_report_fields
from classpulse.session import Session
from classpulse.timebase import PacedFrameIterator
from ml import accuracy as ml_accuracy
from ml import managed_train


class PackageDTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        shutil.copytree(server.ROOT / "configs", self.root / "configs")
        shutil.copytree(server.ROOT / "web", self.root / "web")
        self.catalog = RecordingCatalog(self.root)
        self.ledger = Ledger(self.catalog.runtime / "reports.sqlite3")
        self.monitor = Monitor(self.root)
        self.exam_runner = ExamDiagnosticRunner(self.root, busy_guard=lambda: False, root_provider=lambda: self.root)
        for attr, value in {
            "ROOT": self.root,
            "monitor": self.monitor,
            "ledger": self.ledger,
            "exam_runner": self.exam_runner,
            "MIN_FREE_BYTES": 0,
            "UPLOAD_COORDINATOR": UploadCoordinator(),
        }.items():
            self.enterContext(patch.object(server, attr, value))
        self.client = self.enterContext(TestClient(server.app))

    def test_upload_coordinator_enforces_concurrency_and_atomic_disk_reservations(self):
        uploads = self.root / "private-data" / "recordings" / "uploads"
        coord = UploadCoordinator()
        t1 = coord.begin(uploads, expected_bytes=500, min_free_bytes=0, max_concurrent=1)
        with self.assertRaises(RecordingError) as sat:
            coord.begin(uploads, expected_bytes=100, min_free_bytes=0, max_concurrent=1)
        self.assertEqual(sat.exception.status, 429)
        coord.release(t1)

        # Atomic reservation subtracts active expected_bytes from available disk free bytes
        free_now = shutil.disk_usage(uploads).free
        t2 = coord.begin(uploads, expected_bytes=1024, min_free_bytes=0, max_concurrent=2)
        with self.assertRaises(RecordingError) as low:
            coord.begin(uploads, expected_bytes=500, min_free_bytes=free_now - 1200, max_concurrent=2)
        self.assertEqual(low.exception.status, 507)
        coord.release(t2)
        self.assertEqual(coord.state(), {"active": 0, "reserved_bytes": 0})

    def test_spoofed_content_length_upload_aborts_before_spooling(self):
        with patch.object(server, "MAX_RECORDING_BYTES", 50):
            # 1) Normal oversize multipart body triggers 413 in middleware before touching uploads/
            res = self.client.post(
                "/api/recordings/upload",
                files={"file": ("oversize.mp4", b"x" * 70000, "video/mp4")},
            )
            self.assertEqual(res.status_code, 413)
            uploads_dir = self.root / "private-data/recordings/uploads"
            self.assertTrue(not uploads_dir.exists() or list(uploads_dir.iterdir()) == [])

            # 2) Spoofed small Content-Length header on a large streamed body still aborts at 65536+ limit
            import anyio
            async def spoofed_call():
                scope = {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "POST",
                    "scheme": "http",
                    "path": "/api/recordings/upload",
                    "raw_path": b"/api/recordings/upload",
                    "query_string": b"",
                    "headers": [(b"host", b"127.0.0.1:8000"), (b"content-length", b"100"), (b"content-type", b"multipart/form-data; boundary=abc")],
                    "client": ("127.0.0.1", 12345),
                    "server": ("127.0.0.1", 8000),
                }
                head = (
                    b"--abc\r\n"
                    b'Content-Disposition: form-data; name="file"; filename="a.mp4"\r\n'
                    b"Content-Type: video/mp4\r\n\r\n"
                )
                chunks = [
                    {"type": "http.request", "body": head + b"x" * 40000, "more_body": True},
                    {"type": "http.request", "body": b"x" * 40000, "more_body": False},
                ]
                idx = 0
                sent = []
                async def receive():
                    nonlocal idx
                    if idx < len(chunks):
                        item = chunks[idx]; idx += 1; return item
                    return {"type": "http.disconnect"}
                async def send(msg):
                    sent.append(msg)
                await server.app(scope, receive, send)
                return sent
            sent = anyio.run(spoofed_call)
            self.assertEqual(sent[0]["status"], 413)

    def test_long_recording_uses_disk_backed_detection_history_and_rejects_stale_gaps(self):
        img = np.zeros((96, 160, 3), dtype=np.uint8)
        # 150-second recording @ 2 FPS = 300 frames (> old maxlen=200), with a 10s camera gap [20..30)
        timestamps = [i * 0.5 for i in range(300) if not (20.0 <= i * 0.5 < 30.0)]
        teachers = {}
        for idx, t in enumerate(timestamps):
            if t < 20.0:
                teachers[idx] = [Prediction(idx, t, (10.0, 10.0, 50.0, 60.0), "E02", "1", "teacher", 0.91, "synthetic")]
            else:
                teachers[idx] = [Prediction(idx, t, (80.0, 20.0, 120.0, 70.0), "E02", "1", "teacher", 0.87, "synthetic")]
        fusion = Fusion(SyntheticDetector(teachers), None, cadence=1, role_confirmation_confidence=0.449, sampling_period=0.5)
        session = Session(self.catalog.runtime, 150, 0.5, fusion)
        session.ledger = self.ledger
        session.run(
            (Frame(idx, t, img, source_pts_seconds=t) for idx, t in enumerate(timestamps)),
            frame_period=0.5,
        )
        # In-memory snapshot stays strictly bounded at 60 frames while disk store indexes all 280
        self.assertLessEqual(len(session.snapshot["recent_frames"]), 60)
        store = DetectionStore(self.ledger.path.parent / "detections.sqlite3")
        self.assertEqual(store.count(session.id), len(timestamps))

        # Historical timestamp t=10.0 was evicted from recent_frames yet retrieves exact box via API
        early = self.client.get(f"/api/monitor/{session.id}/detections", params={"t": 10.0})
        self.assertEqual(early.status_code, 200)
        self.assertEqual(early.json()["frame"]["detections"][0]["box_xyxy"], [10.0, 10.0, 50.0, 60.0])

        # Gap timestamp t=25.0 (tolerance=0.75) returns frame=None (no stale detection leak)
        gap = self.client.get(f"/api/monitor/{session.id}/detections", params={"t": 25.0, "tolerance": 0.75})
        self.assertEqual(gap.status_code, 200)
        self.assertIsNone(gap.json()["frame"])

    def test_unvalidated_negative_evidence_adverse_judgments_require_human_review(self):
        rep = self.ledger.sync(
            "sess-neg-1",
            [{"type": "Class Start Report", "status": "Not attended", "event_at": 900.0, "generated_at": 900.0, "actual_start": "Not attended"}],
            lecture_id="LEC-NEG-1",
            source_mode="recorded_neural",
            context={"date": "2026-12-08", "timezone": "Asia/Kolkata", "period": "1", "room": "R1", "teacher": "T1",
                     "scheduled_start": "09:00", "scheduled_end": "09:30",
                     "negative_evidence": {"confirmed": True, "field_validated": False}},
        )[0]
        off = rep["official_fields"]
        self.assertTrue(off["adverse_judgment_provisional"])
        self.assertTrue(off["requires_human_review"])
        self.assertFalse(off["definitive_adverse_judgment_allowed"])
        self.assertIn("PROVISIONAL (HUMAN REVIEW REQUIRED)", off["effective_judgment_status"])

        csv_res = self.client.get(f"/api/reports/{rep['report_id']}/export?format=csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("PROVISIONAL (HUMAN REVIEW REQUIRED)", csv_res.text)

        # Confirming via human review explicitly permits judgment finalization
        rev_res = self.client.post(f"/api/reports/{rep['report_id']}/review", json={"status": "confirmed", "note": "Verified by reviewer"})
        self.assertEqual(rev_res.status_code, 200)
        updated = self.ledger.current("sess-neg-1")[0]["official_fields"]
        self.assertFalse(updated["requires_human_review"])
        self.assertTrue(updated["definitive_adverse_judgment_allowed"])

    def test_evaluation_reports_selective_coverage_and_overall_accuracy_counterexample(self):
        # 1 correct negative + 9 abstentions (missed teacher boxes): selective=1.0, coverage=0.1, overall=0.1
        frames = [
            {"teacher_boxes": [], "teacher_predictions": [], "teacher_present": False},
            *[
                {"teacher_boxes": [(10, 10, 40, 60)], "teacher_predictions": [], "teacher_present": None}
                for _ in range(9)
            ],
        ]
        res = evaluate(frames, threshold=0.449, nms=0.70, profile_digest="abc123")
        self.assertEqual(res["selective_accuracy"], 1.0)
        self.assertEqual(res["decision_coverage"], 0.1)
        self.assertEqual(res["correct_over_all_frames"], 0.1)
        self.assertEqual(res["abstained_frames"], 9)
        self.assertEqual(res["total_frames"], 10)
        self.assertEqual(res["profile_digest"], "abc123")

        # Also check ml.accuracy role_metrics separation
        ml_payload = {
            "version": "1",
            "split": "validation",
            "frames": [
                {
                    "id": f"f{i}",
                    "recording": "rec1",
                    "timestamp": float(i),
                    "image": f"f{i}.jpg",
                    "width": 100,
                    "height": 100,
                    "reviewed": True,
                    "teacher_boxes": [] if i == 0 else [[10.0, 10.0, 40.0, 60.0]],
                    "verified_absent": i == 0,
                    "teacher_predictions": [],
                    "role_present": False if i == 0 else None,
                }
                for i in range(10)
            ],
        }
        analyzed = ml_accuracy.analyze(ml_payload, threshold=0.449, nms=0.70)
        self.assertEqual(analyzed["role_metrics"]["selective_accuracy"], 1.0)
        self.assertEqual(analyzed["role_metrics"]["decision_coverage"], 0.1)
        self.assertEqual(analyzed["role_metrics"]["correct_over_all_frames"], 0.1)

    def test_paced_iterator_and_performance_separate_source_rate_from_wall_throughput(self):
        def slow_stream():
            for i in range(5):
                if i == 2:
                    time.sleep(0.18)
                yield Frame(i, i * 0.05, np.zeros((32, 32, 3), dtype=np.uint8))

        paced = PacedFrameIterator(slow_stream(), pace_factor=1.0, max_lag_seconds=0.08)
        collected = list(paced)
        self.assertGreaterEqual(paced.dropped_frames, 1)
        self.assertLess(len(collected), 5)

        rec = PerformanceRecorder(mode="recorded_neural", model_checksum="deadbeef", configuration={}, sampling_period=0.5)
        rec.add(timestamp=0.0, total_ms=50.0, decode_ms=1.0, inference_ms=40.0, observed=True)
        rec.add(timestamp=0.5, total_ms=10.0, decode_ms=1.0, inference_ms=5.0, observed=True)
        rec.record_pacing(queue_wait_ms=12.5, dropped_frames=1)
        snap = rec.snapshot(actual_device="cpu")
        self.assertEqual(snap["source_sampling_fps"], 2.0)
        self.assertEqual(snap["cold_first_frame_total_ms"], 50.0)
        self.assertEqual(snap["warm_p50_total_ms"], 10.0)
        self.assertEqual(snap["backpressure_dropped_frames"], 1)
        self.assertIn("wall_clock_fps", snap)

    def test_managed_train_binds_command_target_and_records_hashes(self):
        exp_dir = self.root / "runs" / "exp-bound"
        bound = managed_train.bind_command_to_directory(["python", "-m", "ultralytics", "epochs=1"], exp_dir)
        self.assertIn(f"project={exp_dir.parent.resolve()}", bound)
        self.assertIn("name=exp-bound", bound)

        with self.assertRaises(RuntimeError):
            managed_train.bind_command_to_directory(
                ["python", "-m", "ultralytics", f"project={self.root / 'other'}"],
                exp_dir,
            )

        data_yaml = self.root / "configs" / "selected-model.json"
        managed_train.main([
            "--experiment-id", "exp-1",
            "--directory", str(exp_dir),
            "--data-yaml", str(data_yaml),
            "--seed", "42",
            "--", "python3", "-c", "print('ok')",
        ])
        prov = [json.loads(line) for line in (exp_dir / "provenance.jsonl").read_text().splitlines()]
        self.assertEqual(prov[-1]["outcome"], "completed")
        self.assertEqual(prov[-1]["seed"], 42)
        self.assertEqual(len(prov[-1]["dataset_sha256"]), 64)

    def test_evaluation_endpoint_exposes_metric_semantics_and_keeps_field_pending(self):
        res = self.client.get("/api/evaluation")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["metric_semantics"]["headline_requires_all_frame_denominator"])
        self.assertEqual(len(data["metric_semantics"]["profile_digest"]), 64)
        self.assertFalse(data["independent_field_evaluation"]["available"])

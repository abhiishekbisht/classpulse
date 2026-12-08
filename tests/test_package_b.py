"""Work Package B acceptance tests covering F05, F06, F08, F09, and F18."""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np

from classpulse import server
from classpulse.calibration import CameraCalibration
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor
from classpulse.recordings import RecordingCatalog
from classpulse.session import Phase, Session
from classpulse.tracking import TrackingConfig


def _pixel_frame(t: float, idx: int | None = None, *, value: int = 24) -> Frame:
    img = np.full((96, 160, 3), value, dtype=np.uint8)
    # Encode timestamp marker into top-left pixels so each frame's PNG bytes are distinct.
    img[0, 0] = [idx or int(t) % 250, int(t) % 250, (int(t * 10) % 250)]
    return Frame(idx if idx is not None else int(round(t)), float(t), img, source_pts_seconds=float(t))


def _box_center(x: float, width: float = 56.0) -> tuple[float, float, float, float]:
    return (x - width / 2.0, 12.0, x + width / 2.0, 48.0)


def _calibration() -> CameraCalibration:
    zone = [[0.0, 0.0], [0.49, 0.0], [0.49, 1.0], [0.0, 1.0]]
    return CameraCalibration.from_dict(
        {
            "teaching_zone": zone,
            "seating_zone": zone,
            "entrance_exit_line": {"start": [0.5, 0.2], "end": [0.5, 0.8]},
        }
    )


class PackageBTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.catalog = RecordingCatalog(self.root)
        self.ledger = Ledger(self.catalog.runtime / "reports.sqlite3")
        self.monitor = Monitor(self.root)
        for attr, value in {
            "ROOT": self.root,
            "monitor": self.monitor,
            "ledger": self.ledger,
            "MIN_FREE_BYTES": 0,
        }.items():
            self.enterContext(patch.object(server, attr, value))
        self.client = self.enterContext(TestClient(server.app))

    def _grant(self, item: dict, **overrides) -> tuple[Path, Path]:
        folder = self.root / "private-data" / "recording-authorizations"
        evidence = folder / "evidence" / "pkg-b-receipt.txt"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_bytes(b"package-b-review-receipt")
        now = datetime.now(timezone.utc)
        grant = {
            "recording_id": item["id"],
            "recording_sha256": item["checksum"],
            "permission_verified": True,
            "reviewed_by": "test-reviewer",
            "institution": "test-fixture",
            "recording_kind": "lecture",
            "purposes": ["media_validation", "local_playback", "lecture_analysis", "evidence_retention"],
            "retention_days": 7,
            "valid_from": (now - timedelta(hours=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "evidence_file": evidence.name,
            "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        }
        grant.update(overrides)
        manifest = folder / f"{item['id']}.json"
        manifest.write_text(json.dumps(grant))
        return manifest, evidence

    def _occurrence(self, source: str, **overrides) -> dict:
        row = {
            "lecture_id": "L-2026-12-08-P1",
            "date": "2026-12-08",
            "timezone": "Asia/Kolkata",
            "period": "1",
            "room": "Room 204",
            "classroom_id": "204",
            "subject": "Algorithms",
            "teacher": "Prof. Assigned",
            "start": "09:00",
            "end": "09:30",
            "source": source,
            "capture_offset_seconds": 0,
            "monitoring_mode": "recorded_neural",
        }
        row.update(overrides)
        return row

    def test_f05_raw_detector_confidence_bands_and_negative_evidence(self):
        snapshots = []
        teachers = {
            0: [Prediction(0, 0.0, _box_center(40), "E02", "1", "teacher", 0.72, "synthetic"),
                Prediction(0, 0.0, _box_center(80), "E02", "1", "teacher", 0.94, "synthetic")],
            1: [Prediction(1, 1.0, _box_center(40), "E02", "1", "teacher", 0.78, "synthetic")],
            2: [Prediction(2, 2.0, _box_center(40), "E02", "1", "teacher", 0.52, "synthetic")],
            3: [Prediction(3, 3.0, _box_center(40), "E02", "1", "teacher", 0.25, "synthetic")],  # sub-threshold (<0.449)
        }
        session = Session(
            self.catalog.runtime,
            30,
            1.0,
            Fusion(SyntheticDetector(teachers), role_confirmation_confidence=0.449),
            role_confirmation_threshold=0.449,
            negative_evidence_seconds=4.0,
            negative_evidence_min_samples=4,
            on_publish=lambda s: snapshots.append(s),
        )
        # Frames 0..3 evaluate bands/subthreshold; frames 4..5 are brief empty (<4s -> unknown);
        # frames 6..10 complete >=4s/4 samples healthy empty -> confirmed ABSENT.
        session.run(_pixel_frame(t, idx=t) for t in range(11))

        sampled = [s for s in snapshots if s["frame"]["camera_health"] == "healthy"]
        by_elapsed = {round(s["elapsed"], 2): s for s in sampled}

        self.assertEqual(by_elapsed[0.0]["frame"]["teacher_present"], "YES")
        self.assertAlmostEqual(by_elapsed[0.0]["frame"]["highest_box_confidence"], 0.94)
        self.assertEqual(by_elapsed[0.0]["frame"]["confidence_color"], "green")
        self.assertFalse(by_elapsed[0.0]["frame"]["role_confirmed"])

        self.assertEqual(by_elapsed[1.0]["frame"]["confidence_color"], "yellow")
        self.assertEqual(by_elapsed[2.0]["frame"]["confidence_color"], "red")

        self.assertEqual(by_elapsed[3.0]["frame"]["teacher_present"], "NO")
        self.assertIsNone(by_elapsed[3.0]["frame"]["confidence"])
        self.assertEqual(by_elapsed[3.0]["frame"]["confidence_color"], "N/A")
        self.assertEqual(by_elapsed[3.0]["frame"]["sub_threshold_candidates"], 1)

        # At t=3 and t=4, negative evidence is NOT yet confirmed -> MUST stay unknown, not absent.
        self.assertEqual(by_elapsed[3.0]["observation_state"], "unknown")
        self.assertFalse(by_elapsed[3.0]["negative_evidence"]["confirmed"])
        # At t=8..10 (>=4s & >=4 samples from t=4), negative evidence confirms absent.
        self.assertEqual(by_elapsed[8.0]["observation_state"], "absent")
        self.assertTrue(by_elapsed[8.0]["negative_evidence"]["confirmed"])
        self.assertFalse(by_elapsed[8.0]["negative_evidence"]["field_validated"])

        # Tail [11, 30) has no frames -> no_data, frame output N/A.
        final = snapshots[-1]
        self.assertEqual(final["frame"]["teacher_present"], "N/A")
        self.assertEqual(final["frame"]["camera_health"], "no_data")
        self.assertIsNone(final["frame"]["confidence"])
        self.assertEqual(final["totals"]["no_data"], 19.0)
        self.assertEqual(sum(final["totals"].values()), 30.0)

    def test_f05_healthy_negative_first_15_minutes_vs_camera_failure(self):
        # 1) Continuous healthy empty observations across [0, 900] -> Not attended + evidence frames
        session_neg = Session(
            self.catalog.runtime,
            1800,
            60.0,
            Fusion(SyntheticDetector({}), role_confirmation_confidence=0.449),
            role_confirmation_threshold=0.449,
            tracking_config=TrackingConfig(interruption_gap_seconds=65.0),
            negative_evidence_seconds=120.0,
            negative_evidence_min_samples=3,
            evidence_allowed=True,
        )
        session_neg.metadata.update(
            occurrence=self._occurrence("gen"),
            lecture_id="NEG-1",
            source_id="gen",
            source_mode="application_generated_test",
            date="2026-12-08",
            timezone="Asia/Kolkata",
            period="1",
            scheduled_start="09:00",
            scheduled_end="09:30",
        )
        snap_neg = session_neg.run(_pixel_frame(t * 60.0, idx=t) for t in range(30))
        self.assertEqual(snap_neg["start_status"], "Not attended")
        reports_neg = self.ledger.current(session_neg.id)
        start_rep = next(r for r in reports_neg if r["report"]["type"] == "Class Start Report")
        self.assertEqual(start_rep["report"]["status"], "Not attended")
        self.assertEqual(start_rep["official_fields"]["actual_start"], "Not attended")
        self.assertGreaterEqual(len(start_rep["evidence"]), 1)

        # 2) Camera outage / gap in [0, 900] -> Needs review / no data, NEVER Not attended
        session_gap = Session(
            self.catalog.runtime,
            1800,
            60.0,
            Fusion(SyntheticDetector({}), role_confirmation_confidence=0.449),
            role_confirmation_threshold=0.449,
            negative_evidence_seconds=120.0,
            negative_evidence_min_samples=3,
        )
        # Skip 300..660s (> interruption_gap_seconds), creating NO_DATA inside first 15 min.
        times = [0, 60, 120, 180, 720, 780, 840, 900, 960]
        snap_gap = session_gap.run(_pixel_frame(t, idx=i) for i, t in enumerate(times))
        self.assertNotEqual(snap_gap["start_status"], "Not attended")
        self.assertEqual(snap_gap["start_status"], "Needs review / no data")

    def test_f06_late_arrival_without_doorway_calibration_and_offset_clip(self):
        # Partial clip starts +360s after 09:00 with NO doorway calibration (geometry=None).
        # Teacher observed in room starting at 360s -> Late start at 360s (NOT backdated to 0s).
        teachers = {
            i: [Prediction(i, float(360 + i), _box_center(40), "E02", "1", "teacher", 0.91, "synthetic")]
            for i in range(5)
        }
        occ = self._occurrence("gen-offset", capture_offset_seconds=360)
        session = Session(
            self.catalog.runtime,
            1800,
            1.0,
            Fusion(SyntheticDetector(teachers), role_confirmation_confidence=0.449),
            geometry=None,
            role_confirmation_threshold=0.449,
            evidence_allowed=True,
        )
        session.metadata.update(
            occurrence=occ,
            lecture_id=occ["lecture_id"],
            room=occ["room"],
            classroom_id=occ["classroom_id"],
            teacher=occ["teacher"],
            subject=occ["subject"],
            date=occ["date"],
            timezone=occ["timezone"],
            period=occ["period"],
            scheduled_start=occ["start"],
            scheduled_end=occ["end"],
            schedule=f"{occ['start']}–{occ['end']}",
            source_id="gen-offset",
            source_mode="application_generated_test",
        )
        snap = session.run(_pixel_frame(360 + i, idx=i) for i in range(5))
        self.assertEqual(snap["duration"], 1800)
        self.assertEqual(snap["start_status"], "Late start")
        self.assertEqual(snap["first_seen"], 360.0)
        self.assertEqual(snap["confirmed_at"], 362.0)
        self.assertEqual(snap["arrival_basis"], "observed_classroom_presence_no_doorway_calibration")
        self.assertEqual(snap["totals"]["no_data"], 1795.0)
        reports = self.ledger.current(session.id)
        start_rep = next(r for r in reports if r["report"]["type"] == "Class Start Report")
        self.assertAlmostEqual(start_rep["report"]["minutes_late"], 6.0)
        self.assertEqual(start_rep["official_fields"]["actual_start"], "2026-12-08T09:06:00+05:30")
        self.assertEqual(start_rep["official_fields"]["confirmed_at_iso"], "2026-12-08T09:06:02+05:30")
        self.assertEqual(len(start_rep["evidence"]), 2)
        self.assertEqual({e["frame_role"] for e in start_rep["evidence"]}, {"event", "confirmation"})

    def test_f08_f09_f18_late_early_return_evidence_restart_exports_and_history(self):
        # Generate a real blank video and upload a reviewed copy with evidence_retention enabled.
        gen = self.catalog.generate_blank()
        with self.catalog.connect() as db:
            gen_path = Path(db.execute("SELECT path FROM recordings WHERE id=?", (gen["id"],)).fetchone()[0])
        up = self.client.post(
            "/api/recordings/upload",
            files={"file": ("lecture.mp4", gen_path.read_bytes(), "video/mp4")},
        ).json()["recording"]
        manifest, evidence_doc = self._grant(up)
        self.assertEqual(self.client.post(f"/api/recordings/{up['id']}/validate").status_code, 200)

        occ = self._occurrence(up["id"], lecture_id="L-FULL-B")
        self.assertEqual(self.client.put("/api/timetable", json=[occ]).status_code, 200)

        # Build timeline: [0..400) no_data, [400..1200) present (entry at 401 -> late start),
        # [1200..1206) exit -> early end at 1200 (confirmed 1201), return at 1206 (confirmed 1207).
        times = [399, 400, 401, 402, 403, 1197, 1198, 1199, 1200, 1201, 1202, 1203, 1204, 1205, 1206, 1207, 1208, 1799]
        centers = [None, 56, 44, 44, 44, 44, 44, 44, 56, 56, 56, 56, 56, 56, 44, 44, 44, 44]
        teachers = {}
        for idx, (t, x) in enumerate(zip(times, centers)):
            if x is not None:
                teachers[idx] = [Prediction(idx, float(t), _box_center(x * 1.6), "E02", "1", "teacher", 0.93, "synthetic")]

        session = Session(
            self.catalog.runtime,
            1800,
            2.0,
            Fusion(SyntheticDetector(teachers), role_confirmation_confidence=0.449),
            geometry=_calibration(),
            room=occ["room"],
            model="teacher_yolo11n",
            version="E02",
            role_confirmation_threshold=0.449,
            evidence_allowed=True,
            evidence_retention_days=7,
        )
        session.metadata.update(
            occurrence=occ,
            lecture_id=occ["lecture_id"],
            classroom_id=occ["classroom_id"],
            subject=occ["subject"],
            teacher=occ["teacher"],
            date=occ["date"],
            timezone=occ["timezone"],
            period=occ["period"],
            scheduled_start=occ["start"],
            scheduled_end=occ["end"],
            schedule=f"{occ['start']}–{occ['end']}",
            source_id=up["id"],
            source_mode="recorded_neural",
        )
        session.run(_pixel_frame(float(t), idx=idx) for idx, t in enumerate(times))
        self.assertEqual(session.phase, Phase.COMPLETED)

        reports = self.ledger.current(session.id)
        by_type = {r["report"]["type"]: r for r in reports}
        self.assertEqual(set(by_type), {"Class Start Report", "Early End Report", "Final lecture summary"})

        start_rep = by_type["Class Start Report"]
        self.assertEqual(start_rep["report"]["status"], "Late start")
        self.assertEqual(start_rep["report"]["event_at"], 401.0)
        self.assertEqual(start_rep["report"]["confirmed_at"], 402.0)

        early_rep = by_type["Early End Report"]
        self.assertEqual(early_rep["report"]["event_at"], 1200.0)
        self.assertEqual(early_rep["report"]["confirmed_at"], 1201.0)
        self.assertEqual(early_rep["report"]["return_at"], 1206.0)
        self.assertEqual(early_rep["report"]["return_confirmed_at"], 1207.0)
        early_hist = self.ledger.history(early_rep["report_id"])
        self.assertEqual(early_hist[0]["report"]["event_at"], 1200.0)
        self.assertIsNone(early_hist[0]["report"]["return_at"])
        self.assertEqual(early_hist[-1]["report"]["return_at"], 1206.0)

        summary_rep = by_type["Final lecture summary"]
        self.assertEqual(summary_rep["report"]["duration"], 1800)
        self.assertEqual(summary_rep["official_fields"]["scheduled_duration_minutes"], 30.0)
        self.assertEqual(summary_rep["official_fields"]["date"], "2026-12-08")
        self.assertEqual(summary_rep["official_fields"]["period"], "1")
        self.assertEqual(summary_rep["official_fields"]["room"], "Room 204")
        self.assertEqual(summary_rep["official_fields"]["teacher"], "Prof. Assigned")

        # Verify JSON, CSV, and HTML exports preserve authoritative fields.
        json_exp = self.client.get(f"/api/reports/{early_rep['report_id']}/export?format=json").json()
        self.assertEqual(json_exp[-1]["official_fields"]["teacher"], "Prof. Assigned")
        self.assertEqual(json_exp[-1]["official_fields"]["return_time"], "2026-12-08T09:20:06+05:30")

        csv_text = self.client.get(f"/api/reports/{early_rep['report_id']}/export?format=csv").text
        csv_rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(csv_rows[-1]["Date"], "2026-12-08")
        self.assertEqual(csv_rows[-1]["Period"], "1")
        self.assertEqual(csv_rows[-1]["Room"], "Room 204")
        self.assertEqual(csv_rows[-1]["Teacher"], "Prof. Assigned")
        self.assertEqual(csv_rows[-1]["Return time"], "2026-12-08T09:20:06+05:30")

        html_text = self.client.get(f"/api/reports/{summary_rep['report_id']}/export?format=html").text
        self.assertIn("Prof. Assigned", html_text)
        self.assertIn("Room 204", html_text)
        self.assertIn("2026-12-08", html_text)

        # Verify actual evidence PNG bytes & checksums survive simulated app restart.
        ev_items = start_rep["evidence"]
        self.assertEqual(len(ev_items), 2)
        ev_id = ev_items[0]["evidence_id"]
        restarted_ledger = Ledger(self.ledger.path)
        with patch.object(server, "ledger", restarted_ledger), patch.object(server, "monitor", Monitor(self.root)):
            meta = self.client.get(f"/api/evidence/{ev_id}")
            self.assertEqual(meta.status_code, 200)
            img_res = self.client.get(f"/api/evidence/{ev_id}/image")
            self.assertEqual(img_res.status_code, 200)
            self.assertTrue(img_res.content.startswith(b"\x89PNG"))
            self.assertEqual(hashlib.sha256(img_res.content).hexdigest(), ev_items[0]["content_sha256"])

            # Revoking authorization blocks evidence retrieval immediately.
            manifest.unlink()
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}").status_code, 403)
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 403)

            # Re-granting without evidence_retention still denies evidence retrieval.
            self._grant(up, purposes=["media_validation", "local_playback", "lecture_analysis"])
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 403)

            # Re-granting with expired window denies evidence retrieval.
            past = datetime.now(timezone.utc) - timedelta(minutes=5)
            self._grant(up, valid_until=past.isoformat())
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 403)

            # Restoring grant allows access again, unless file on disk was tampered (409).
            self._grant(up)
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 200)
            ev_path = self.catalog.runtime / "evidence" / ev_items[0]["file_relpath"]
            ev_path.write_bytes(b"corrupted")
            self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 409)

    def test_f09_caller_metadata_and_scripted_frames_never_fabricate_images(self):
        # 1) Scripted SimpleNamespace frame with evidence_allowed=True produces NO fake PNGs.
        teachers = {t: [Prediction(t, float(t), _box_center(40), "script", "1", "teacher", 0.92, "script")] for t in range(3)}
        session = Session(self.catalog.runtime, 10, 1.0, Fusion(SyntheticDetector(teachers)), scripted=True, evidence_allowed=True)
        from types import SimpleNamespace
        fake_img = SimpleNamespace(shape=(100, 100, 3))
        session.run(Frame(t, float(t), fake_img) for t in range(3))
        self.assertEqual(self.ledger.session_evidence(session.id), [])

        # 2) Institutional recording with lecture_analysis ONLY (no evidence_retention) captures zero frames.
        _, path = (lambda item: (item, Path(self.catalog.connect().execute("SELECT path FROM recordings WHERE id=?", (item["id"],)).fetchone()[0])))(self.catalog.generate_blank())
        up = self.client.post("/api/recordings/upload", files={"file": ("no_ret.mp4", path.read_bytes(), "video/mp4")}).json()["recording"]
        self._grant(up, purposes=["media_validation", "lecture_analysis"])
        self.assertEqual(self.client.post(f"/api/recordings/{up['id']}/validate").status_code, 200)
        with self.catalog.analysis(up["id"]) as src:
            self.assertFalse(src.evidence_allowed)

    def test_f18_durable_history_no_exceptions_failed_cancelled_isolation_and_read_only_queries(self):
        # 1) Completed on-time session with zero exception reports (only summary)
        s_ok = Session(self.catalog.runtime, 10, 1.0, Fusion(SyntheticDetector({})))
        s_ok.metadata.update(room="Room 101", teacher="Teacher A")
        s_ok.run(_pixel_frame(float(t), idx=t) for t in range(2))

        # 2) Failed session (zero reports)
        s_fail = Session(self.catalog.runtime, 10, 1.0, Fusion(SyntheticDetector({})))
        s_fail.metadata.update(room="Room 102", teacher="Teacher B")
        pkt = _pixel_frame(0.0, idx=0)
        with self.assertRaises(ValueError):
            s_fail.run([pkt, pkt])
        self.assertEqual(s_fail.phase, Phase.FAILED)

        # 3) Cancelled session (zero reports)
        s_cancel = Session(self.catalog.runtime, 10, 1.0, Fusion(SyntheticDetector({})))
        s_cancel.metadata.update(room="Room 103", teacher="Teacher C")
        s_cancel.cancel.set()
        s_cancel.run([pkt])
        self.assertEqual(s_cancel.phase, Phase.CANCELLED)

        # All three appear in /api/history and reopen independently without cross-session contamination.
        hist = self.client.get("/api/history").json()
        by_id = {row["session_id"]: row for row in hist}
        self.assertEqual(by_id[s_ok.id]["lifecycle"], "COMPLETED")
        self.assertEqual(by_id[s_fail.id]["lifecycle"], "FAILED")
        self.assertEqual(by_id[s_cancel.id]["lifecycle"], "CANCELLED")

        detail_fail = self.client.get(f"/api/history/{s_fail.id}")
        self.assertEqual(detail_fail.status_code, 200)
        self.assertEqual(detail_fail.json()["session"]["room"], "Room 102")
        self.assertEqual(detail_fail.json()["reports"], [])

        detail_ok = self.client.get(f"/api/history/{s_ok.id}")
        self.assertEqual(detail_ok.status_code, 200)
        self.assertEqual(detail_ok.json()["session"]["room"], "Room 101")
        self.assertEqual(len(detail_ok.json()["reports"]), 1)

        # Verify read methods use Ledger.read() and do NOT call Ledger.transaction() (BEGIN IMMEDIATE).
        with patch.object(self.ledger, "transaction", side_effect=AssertionError("read path opened write transaction")):
            self.assertEqual(len(self.ledger.list_sessions()), 3)
            self.assertIsNotNone(self.ledger.get_session(s_ok.id))
            self.assertEqual(len(self.ledger.current(s_ok.id)), 1)
            self.assertEqual(self.ledger.events(s_ok.id), [])
            self.assertEqual(self.ledger.session_evidence(s_ok.id), [])

    def test_governance_imported_review_does_not_grant_lecture_or_evidence_retention(self):
        # Verify the recovered scope model (local_video_inspection, sample_frame_extraction,
        # local_annotation, retention_days="UNKNOWN") cannot be accepted as lecture/evidence permission.
        _, path = (lambda item: (item, Path(self.catalog.connect().execute("SELECT path FROM recordings WHERE id=?", (item["id"],)).fetchone()[0])))(self.catalog.generate_blank())
        up = self.client.post("/api/recordings/upload", files={"file": ("gov.mp4", path.read_bytes(), "video/mp4")}).json()["recording"]
        self._grant(
            up,
            purposes=["local_video_inspection", "sample_frame_extraction", "local_annotation"],
            retention_days="UNKNOWN",
        )
        info = self.client.get(f"/api/recordings/{up['id']}").json()
        self.assertFalse(info["can_analyze"])
        self.assertFalse(info["can_retain_evidence"])
        self.assertEqual(self.client.post(f"/api/recordings/{up['id']}/validate").status_code, 403)

    def test_f06_f09_no_doorway_early_departure_return_and_retention_expiry(self):
        # Without doorway calibration, sustained negative evidence triggers Early End Report
        # at the first empty frame (never backdated) and teacher return preserves departure event_at.
        seq = {}
        for t in range(25):
            if t in (0, 1, 2, 3, 20, 21, 22, 23, 24):
                seq[t] = [Prediction(t, float(t), _box_center(60), "E02", "1", "teacher", 0.90, "synthetic")]
        session2 = Session(
            self.catalog.runtime,
            1800,
            1.0,
            Fusion(SyntheticDetector(seq), role_confirmation_confidence=0.449),
            geometry=None,
            role_confirmation_threshold=0.449,
            negative_evidence_seconds=4.0,
            negative_evidence_min_samples=4,
            evidence_allowed=True,
            evidence_retention_days=7,
        )
        session2.metadata.update(source_id=None, source_mode="application_generated_test")
        snap = session2.run(_pixel_frame(float(t), idx=t) for t in range(25))
        self.assertEqual(snap["start_status"], "Started on time")
        self.assertEqual(snap["end_status"], "Ended early")
        reports = self.ledger.current(session2.id)
        self.assertFalse(any(r["report"]["type"] == "Class Start Report" for r in reports))
        early = next(r for r in reports if r["report"]["type"] == "Early End Report")
        self.assertEqual(early["report"]["event_at"], 4.0)
        self.assertEqual(early["report"]["confirmed_at"], 8.0)
        self.assertEqual(early["report"]["return_at"], 20.0)
        self.assertEqual({e["frame_role"] for e in early["evidence"]}, {"event", "confirmation", "return"})

        # Caller-supplied metadata via POST /evidence cannot serve an image from /api/evidence/{id}/image.
        spoof = self.client.post(
            f"/api/reports/{early['report_id']}/evidence",
            json={
                "evidence_id": "caller-spoof-1",
                "event_at": 4.0,
                "source": "caller",
                "reference": "file:///etc/passwd",
            },
        )
        self.assertEqual(spoof.status_code, 200)
        self.assertEqual(self.client.get("/api/evidence/caller-spoof-1/image").status_code, 404)

        # Retention expiry blocks evidence image retrieval with 410.
        ev_id = early["evidence"][0]["evidence_id"]
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        with self.ledger.transaction() as db:
            row = json.loads(db.execute("SELECT data_json FROM evidence_frames WHERE evidence_id=?", (ev_id,)).fetchone()[0])
            row["expires_at_utc"] = past
            db.execute("UPDATE evidence_frames SET expires_at_utc=?, data_json=? WHERE evidence_id=?", (past, json.dumps(row), ev_id))
        self.assertEqual(self.client.get(f"/api/evidence/{ev_id}/image").status_code, 410)

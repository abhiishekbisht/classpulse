from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient

from classpulse.bulk_import import (
    build_csv_bytes,
    build_xlsx_bytes,
    commit_classroom_import,
    commit_timetable_import,
    preview_classroom_import,
    preview_timetable_import,
)
from classpulse.classroom_timetable import ClassroomRepository
from classpulse.live_feed import LiveFeedManager
from classpulse.punctuality import ScheduledLectureMonitor
import classpulse.server as server
from classpulse.webcam import WebcamInferenceManager


class _MockIdle:
    active = False
    worker = None


class RoutingAndImportsPhase44Tests(unittest.TestCase):
    def test_spa_routes_and_redirect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "configs").mkdir(parents=True)
            (root / "private-data/runtime").mkdir(parents=True)
            (root / "frontend/dist").mkdir(parents=True)
            (root / "frontend/dist/index.html").write_text(
                (Path(__file__).resolve().parents[1] / "frontend/dist/index.html").read_text(),
                encoding="utf-8",
            )
            (root / "configs/inference_profiles.json").write_text(
                (Path(__file__).resolve().parents[1] / "configs/inference_profiles.json").read_text(),
                encoding="utf-8",
            )
            orig_root = server.ROOT
            try:
                server.ROOT = root
                with TestClient(server.app) as client:
                    r_root = client.get("/", follow_redirects=False)
                    self.assertEqual(r_root.status_code, 307)
                    self.assertEqual(r_root.headers["location"], "/studio")

                    for p in ("/studio", "/studio/upload", "/studio/live-feed", "/studio/webcam", "/classrooms", "/classrooms/c1", "/timetable", "/timetable/c1", "/reports", "/reports/history", "/reports/r1", "/lectures/o1"):
                        self.assertEqual(client.get(p).status_code, 200, p)

                    self.assertEqual(client.get("/legacy").status_code, 404)
                    self.assertEqual(client.get("/api/classrooms/import/template.xlsx").status_code, 200)
                    self.assertEqual(client.get("/api/timetable/import/template.csv").status_code, 200)
            finally:
                server.ROOT = orig_root

    def test_classroom_and_timetable_xlsx_csv_imports_idempotency_and_scheduler(self) -> None:
        code = f"IMP-{uuid.uuid4().hex[:6].upper()}"
        cls_repo = ClassroomRepository()
        try:
            # 1. Classroom XLSX import (credentials sanitized, missing calibration marked)
            cls_headers = ["room_code", "department", "camera_label", "stream_url", "credential_ref"]
            cls_rows = [[code, "ECE", "Cam A", "rtsp://admin:pw123@127.0.0.1:8554/classroom", "cred_ece"]]
            xlsx_bytes = build_xlsx_bytes(cls_headers, cls_rows)

            prev = preview_classroom_import("rooms.xlsx", xlsx_bytes)
            self.assertTrue(prev["valid"])
            self.assertEqual(prev["rows"][0]["calibration_status"], "missing")
            self.assertEqual(prev["rows"][0]["credentials_status"], "configured")
            self.assertEqual(prev["rows"][0]["stream_url"], "rtsp://***@127.0.0.1:8554/classroom")
            self.assertNotIn("pw123", str(prev))

            res1 = commit_classroom_import("rooms.xlsx", xlsx_bytes)
            self.assertEqual(res1["created"], 1)

            # Idempotent re-import
            res2 = commit_classroom_import("rooms.xlsx", xlsx_bytes)
            self.assertEqual(res2["created"], 0)
            self.assertEqual(res2["unchanged"], 1)

            # 2. Timetable CSV import (with overlap detection + weekly grid + scheduler trigger)
            now = datetime.now(timezone.utc)
            st_hhmm = (now - timedelta(minutes=1)).strftime("%H:%M")
            et_hhmm = (now + timedelta(minutes=4)).strftime("%H:%M")
            tt_headers = ["room_code", "subject", "assigned_faculty", "day_or_date", "start_time", "end_time", "timezone"]
            tt_rows = [[code, "Embedded Systems", "Dr. K. Bose", now.date().isoformat(), st_hhmm, et_hhmm, "UTC"]]
            tt_csv = build_csv_bytes(tt_headers, tt_rows)

            tt_prev = preview_timetable_import("tt.csv", tt_csv)
            self.assertTrue(tt_prev["valid"])
            tt_res = commit_timetable_import("tt.csv", tt_csv)
            self.assertEqual(tt_res["created_schedules"], 1)
            self.assertEqual(tt_res["created_occurrences"], 1)

            # Idempotent re-import of same timetable
            tt_res2 = commit_timetable_import("tt.csv", tt_csv)
            self.assertEqual(tt_res2["unchanged"], 1)

            # Overlapping lecture in same room rejected in preview
            bad_csv = build_csv_bytes(tt_headers, [[code, "Overlap", "Dr. X", now.date().isoformat(), st_hhmm, et_hhmm, "UTC"]])
            bad_prev = preview_timetable_import("bad.csv", bad_csv)
            self.assertFalse(bad_prev["valid"])
            self.assertEqual(bad_prev["counts"]["error"], 1)

            # Weekly grid layout preview
            grid_csv = build_csv_bytes(["Time", "Tuesday"], [["14:00-15:00", f"Digital Logic | Prof. Sen | {code}"]])
            grid_prev = preview_timetable_import("grid.csv", grid_csv)
            self.assertTrue(grid_prev["valid"])
            self.assertEqual(grid_prev["rows"][0]["schedule_kind"], "recurring")

            # 3. Imported lecture triggers ScheduledLectureMonitor (using unredacted URL in test room)
            room = next(c for c in cls_repo.list_classrooms() if c["room_code"] == code)
            cls_repo.update_classroom(room["id"], camera_stream_url="rtsp://127.0.0.1:8554/classroom")
            lf = LiveFeedManager(Path(__file__).resolve().parents[1], WebcamInferenceManager(Path(__file__).resolve().parents[1]))
            mon = ScheduledLectureMonitor(live_feed=lf, webcam=_MockIdle(), monitor=_MockIdle(), now_fn=lambda: datetime.now(timezone.utc))
            mon.tick()
            self.assertTrue(lf.active)
            lf.stop(mon.active_session_id)
            lf.disconnect()
        finally:
            for c in cls_repo.list_classrooms():
                if c["room_code"] == code:
                    cls_repo.delete_classroom(c["id"])

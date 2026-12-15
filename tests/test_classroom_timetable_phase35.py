from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
import classpulse.server as server


class ClassroomTimetablePhase35Tests(unittest.TestCase):
    def test_classroom_crud_calibration_and_timetable_overlap_prevention(self) -> None:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room_code = f"CS-{uuid.uuid4().hex[:6]}"
        created = cls_repo.create_classroom(
            room_code=room_code,
            department="Computer Science",
            camera_label="Front Cam",
            camera_stream_url="rtsp://admin:secret@127.0.0.1:8554/classroom",
        )
        cid = created["id"]
        try:
            self.assertEqual(created["camera_stream_url"], "rtsp://***@127.0.0.1:8554/classroom")
            self.assertNotIn("secret", str(created))

            # Invalid calibration (< 3 points) rejected
            with self.assertRaises(ValueError):
                cls_repo.save_calibration(cid, {"schema_version": 2, "camera_id": cid, "calibration_id": "c1", "teaching_zone": [[0.1, 0.1], [0.2, 0.2]]})

            # Valid normalized calibration saved via calibration.py
            cal_saved = cls_repo.save_calibration(
                cid,
                {
                    "schema_version": 2,
                    "camera_id": cid,
                    "calibration_id": "c1",
                    "overlaps": [],
                    "teaching_zone": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.6], [0.1, 0.6]],
                    "entry_exit_doorway": [[0.7, 0.1], [0.9, 0.1], [0.9, 0.5], [0.7, 0.5]],
                },
            )
            self.assertIsNotNone(cal_saved["calibration"])
            self.assertEqual(len(cal_saved["calibration"]["teaching_zone"]), 4)

            # Dated schedule creates timezone-aware occurrence
            s1 = tt_repo.create_schedule(
                classroom_id=cid,
                subject="Linear Algebra",
                assigned_faculty="Dr. A. Sharma",
                schedule_kind="dated",
                schedule_date="2026-12-15",
                start_time="09:00",
                end_time="10:00",
                timezone_name="Asia/Kolkata",
            )
            self.assertIn("occurrence", s1)
            self.assertIn("Timetable metadata only", s1["faculty_role_note"])
            self.assertTrue(s1["occurrence"]["scheduled_start_at"].endswith("+00:00"))

            # Overlapping dated lecture in same classroom rejected
            with self.assertRaises(ValueError):
                tt_repo.create_schedule(
                    classroom_id=cid,
                    subject="Physics",
                    assigned_faculty="Prof. B",
                    schedule_kind="dated",
                    schedule_date="2026-12-15",
                    start_time="09:30",
                    end_time="10:30",
                    timezone_name="Asia/Kolkata",
                )

            # Recurring schedule on Monday (weekday 0) + generate occurrence on a Monday
            s2 = tt_repo.create_schedule(
                classroom_id=cid,
                subject="Algorithms",
                assigned_faculty="Dr. C",
                schedule_kind="recurring",
                day_of_week=0,
                start_time="11:00",
                end_time="12:00",
                timezone_name="Asia/Kolkata",
            )
            occ2 = tt_repo.create_occurrence_from_schedule(s2["id"], "2026-12-21")
            self.assertEqual(occ2["occurrence_date"], "2026-12-21")
        finally:
            cls_repo.delete_classroom(cid)

    def test_api_classroom_calibration_timetable_and_409_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "configs").mkdir(parents=True)
            (root / "private-data/runtime").mkdir(parents=True)
            (root / "configs/inference_profiles.json").write_text(
                (Path(__file__).resolve().parents[1] / "configs/inference_profiles.json").read_text(),
                encoding="utf-8",
            )
            orig_root = server.ROOT
            room_id = None
            try:
                server.ROOT = root
                self.addCleanup(clear_auth_overrides, server.app)
                with make_authenticated_client(server.app) as client:
                    r_cls = client.post(
                        "/api/classrooms",
                        json={
                            "room_code": f"API-{uuid.uuid4().hex[:6]}",
                            "department": "ECE",
                            "camera_label": "Cam 1",
                        },
                    )
                    self.assertEqual(r_cls.status_code, 201, r_cls.text)
                    room_id = r_cls.json()["id"]

                    r_cal = client.put(
                        f"/api/classrooms/{room_id}/calibration",
                        json={
                            "schema_version": 2,
                            "camera_id": room_id,
                            "calibration_id": "api-cal",
                            "overlaps": [],
                            "teaching_zone": [[0.1, 0.2], [0.4, 0.2], [0.4, 0.7], [0.1, 0.7]],
                        },
                    )
                    self.assertEqual(r_cal.status_code, 200, r_cal.text)

                    r_s1 = client.post(
                        "/api/timetable/schedules",
                        json={
                            "classroom_id": room_id,
                            "subject": "Signals",
                            "assigned_faculty": "Dr. Rao",
                            "schedule_kind": "dated",
                            "schedule_date": "2026-12-16",
                            "start_time": "10:00",
                            "end_time": "11:00",
                            "timezone": "Asia/Kolkata",
                        },
                    )
                    self.assertEqual(r_s1.status_code, 201, r_s1.text)

                    r_overlap = client.post(
                        "/api/timetable/schedules",
                        json={
                            "classroom_id": room_id,
                            "subject": "Overlap",
                            "assigned_faculty": "Dr. X",
                            "schedule_kind": "dated",
                            "schedule_date": "2026-12-16",
                            "start_time": "10:30",
                            "end_time": "11:30",
                            "timezone": "Asia/Kolkata",
                        },
                    )
                    self.assertEqual(r_overlap.status_code, 409)
            finally:
                if room_id:
                    try:
                        ClassroomRepository().delete_classroom(room_id)
                    except Exception:
                        pass
                server.ROOT = orig_root

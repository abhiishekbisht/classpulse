from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.lecture_history import LectureHistoryRepository
from classpulse.punctuality import LecturePunctualityEngine
import classpulse.server as server


class LectureHistoryPhase39Tests(unittest.TestCase):
    def _create_occ(self, *, date_str: str = "2026-12-10", faculty: str = "Dr. S. Iyer", subject: str = "Databases") -> tuple[str, str, datetime]:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room = cls_repo.create_classroom(room_code=f"P39-{uuid.uuid4().hex[:6]}", department="CS", camera_label="Cam")
        cid = room["id"]
        cls_repo.save_calibration(
            cid,
            {
                "schema_version": 2,
                "camera_id": cid,
                "calibration_id": "cal-p39",
                "overlaps": [],
                "teaching_zone": [[0.05, 0.05], [0.6, 0.05], [0.6, 0.85], [0.05, 0.85]],
                "entry_exit_doorway": [[0.7, 0.05], [0.95, 0.05], [0.95, 0.85], [0.7, 0.85]],
            },
        )
        sched = tt_repo.create_schedule(
            classroom_id=cid,
            subject=subject,
            assigned_faculty=faculty,
            schedule_kind="dated",
            schedule_date=date_str,
            start_time="09:00",
            end_time="10:00",
            timezone_name="UTC",
        )
        occ = sched["occurrence"]
        return cid, occ["id"], datetime.fromisoformat(occ["scheduled_start_at"])

    def test_history_classification_filtering_notifications_and_consolidated_exports(self) -> None:
        cid1, oid1, start1 = self._create_occ(date_str="2026-12-10", faculty="Dr. S. Iyer", subject="Databases")
        cid2, oid2, start2 = self._create_occ(date_str="2026-12-10", faculty="Prof. A. Khan", subject="Compilers")
        cid3, oid3, start3 = self._create_occ(date_str="2026-12-11", faculty="Dr. Z. Roy", subject="AI")
        try:
            eng = LecturePunctualityEngine()
            teach_det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            door_det = [{"box_xyxy": [480.0, 60.0, 560.0, 260.0], "confidence": 0.88}]

            # 1. Completed lecture with late start + departure/return -> Provisional violation
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=420), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=420.0)
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=1500), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=1080.0)
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=1501), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=1505), observation_state="none", candidate_count=0, step_seconds=4.0)
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=1800), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=295.0)
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=3600), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=1800.0)
            eng.finalize_occurrence(oid1, finalized_at=start1 + timedelta(seconds=3600))

            # 2. Normal lecture (on time, >= 75% presence, 0 exceptions) -> Normal lecture
            eng.record_observation(oid2, observed_at=start2 + timedelta(seconds=60), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=60.0)
            eng.record_observation(oid2, observed_at=start2 + timedelta(seconds=3600), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=3540.0)
            eng.finalize_occurrence(oid2, finalized_at=start2 + timedelta(seconds=3600))

            # 3. Camera failure -> uncertain / Insufficient evidence + camera_failure notification
            eng.record_observation(oid3, observed_at=start3 + timedelta(seconds=1000), camera_health="no_data", observation_state="no_data", step_seconds=1000.0)
            eng.finalize_occurrence(oid3, finalized_at=start3 + timedelta(seconds=3600))

            hist = LectureHistoryRepository()
            rows_10 = hist.list_history(date_str="2026-12-10", now=start1 + timedelta(hours=2))
            by_id = {r["occurrence_id"]: r for r in rows_10}
            self.assertEqual(by_id[oid1]["assessment_badge"], "Provisional violation")
            self.assertGreaterEqual(len(by_id[oid1]["departure_return_events"]), 2)
            self.assertGreaterEqual(len(by_id[oid1]["exception_reports"]), 1)
            self.assertEqual(by_id[oid2]["assessment_badge"], "Normal lecture")

            # Filters
            self.assertEqual(len(hist.list_history(classroom_id=cid2, faculty="Khan", status="completed", now=start2 + timedelta(hours=2))), 1)
            self.assertEqual(hist.list_history(classroom_id=cid3, status="uncertain", now=start3 + timedelta(hours=2))[0]["assessment_badge"], "Insufficient evidence")

            # Notifications
            notes = hist.list_notifications(limit=25)
            self.assertTrue(any(n["kind"] == "exception" for n in notes))
            self.assertTrue(any(n["kind"] == "camera_failure" for n in notes))

            # API + consolidated PDF & CSV
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                (root / "configs").mkdir(parents=True)
                (root / "private-data/runtime").mkdir(parents=True)
                (root / "configs/inference_profiles.json").write_text(
                    (Path(__file__).resolve().parents[1] / "configs/inference_profiles.json").read_text(),
                    encoding="utf-8",
                )
                orig_root = server.ROOT
                try:
                    server.ROOT = root
                    self.addCleanup(clear_auth_overrides, server.app)
                    with make_authenticated_client(server.app) as client:
                        self.assertEqual(client.get("/api/lecture-history?date=2026-12-10").status_code, 200)
                        self.assertEqual(client.get("/api/notifications").status_code, 200)
                        pdf_r = client.get("/api/lecture-history/consolidated.pdf?date=2026-12-10")
                        csv_r = client.get("/api/lecture-history/consolidated.csv?date=2026-12-10")
                        self.assertEqual(pdf_r.status_code, 200)
                        self.assertEqual(csv_r.status_code, 200)
                        self.assertIn("Databases", csv_r.text)
                finally:
                    server.ROOT = orig_root
        finally:
            ClassroomRepository().delete_classroom(cid1)
            ClassroomRepository().delete_classroom(cid2)
            ClassroomRepository().delete_classroom(cid3)

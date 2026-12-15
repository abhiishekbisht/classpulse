from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.exception_reports import ExceptionReportRepository
from classpulse.punctuality import LecturePunctualityEngine
import classpulse.server as server


class ExceptionReportsPhase38Tests(unittest.TestCase):
    def _create_occ(self) -> tuple[str, str, datetime]:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room = cls_repo.create_classroom(room_code=f"P38-{uuid.uuid4().hex[:6]}", department="CS", camera_label="Cam")
        cid = room["id"]
        cls_repo.save_calibration(
            cid,
            {
                "schema_version": 2,
                "camera_id": cid,
                "calibration_id": "cal-p38",
                "overlaps": [],
                "teaching_zone": [[0.05, 0.05], [0.6, 0.05], [0.6, 0.85], [0.05, 0.85]],
                "entry_exit_doorway": [[0.7, 0.05], [0.95, 0.05], [0.95, 0.85], [0.7, 0.85]],
            },
        )
        sched = tt_repo.create_schedule(
            classroom_id=cid,
            subject="Networks",
            assigned_faculty="Dr. R. Gupta",
            schedule_kind="dated",
            schedule_date="2026-12-26",
            start_time="10:00",
            end_time="11:00",
            timezone_name="UTC",
        )
        occ = sched["occurrence"]
        return cid, occ["id"], datetime.fromisoformat(occ["scheduled_start_at"])

    def test_zero_observations_and_no_data_produce_no_violations(self) -> None:
        cid1, oid1, start1 = self._create_occ()
        cid2, oid2, start2 = self._create_occ()
        try:
            eng = LecturePunctualityEngine()
            rep_repo = ExceptionReportRepository()

            st_zero = eng.finalize_occurrence(oid1, finalized_at=start1 + timedelta(seconds=3600))
            self.assertEqual(st_zero["presence_ratio"], 0.0)
            self.assertEqual(st_zero["presence_ratio_upper"], 1.0)
            self.assertEqual(st_zero["criterion_75_status"], "PENDING / UNCERTAIN")
            self.assertEqual([r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid1], [])

            eng.record_observation(oid2, observed_at=start2 + timedelta(seconds=1000), camera_health="no_data", observation_state="no_data", step_seconds=1000.0)
            eng.finalize_occurrence(oid2, finalized_at=start2 + timedelta(seconds=3600))
            self.assertEqual([r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid2], [])
        finally:
            ClassroomRepository().delete_classroom(cid1)
            ClassroomRepository().delete_classroom(cid2)

    def test_auto_reports_update_on_return_deduplication_and_exports(self) -> None:
        cid, oid, start = self._create_occ()
        try:
            eng = LecturePunctualityEngine()
            rep_repo = ExceptionReportRepository()
            teach_det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            door_det = [{"box_xyxy": [480.0, 60.0, 560.0, 260.0], "confidence": 0.88}]

            # 1. Late start (+420s) -> auto-generates late_start report immediately
            eng.record_observation(oid, observed_at=start + timedelta(seconds=420), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=420.0)
            reps = [r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid]
            self.assertEqual([r["violation_code"] for r in reps], ["late_start"])

            # 2. Present until +1500s, then doorway + departure -> auto-generates early_departure:1 with return_at=None
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1500), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=1080.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1505), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=5.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1506), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1510), observation_state="none", candidate_count=0, step_seconds=4.0)

            reps2 = {r["report_key"]: r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid}
            self.assertIn("early_departure:1", reps2)
            self.assertIsNone(reps2["early_departure:1"]["return_at"])

            # 3. Subsequent return (+1800s) updates existing early_departure:1 report (no duplicate!)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1800), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=290.0)
            reps3 = {r["report_key"]: r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid}
            self.assertIsNotNone(reps3["early_departure:1"]["return_at"])

            # 4. Doorway departure at +1805s and absent rest of lecture until 3600s -> <75% healthy presence -> below_75_presence report
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1805), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=5.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1806), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1810), observation_state="none", candidate_count=0, step_seconds=4.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=3600), observation_state="none", candidate_count=0, step_seconds=1790.0)
            eng.finalize_occurrence(oid, finalized_at=start + timedelta(seconds=3600))
            eng.finalize_occurrence(oid, finalized_at=start + timedelta(seconds=3600))
            reps4 = [r for r in rep_repo.list_reports() if r["lecture_occurrence_id"] == oid]
            keys = [r["report_key"] for r in reps4]
            self.assertEqual(len(keys), len(set(keys)))
            self.assertIn("below_75_presence", keys)

            # 5. API list, filter, review, and PDF/CSV/JSON downloads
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
                        r_list = client.get("/api/exception-reports?violation_code=late_start")
                        self.assertEqual(r_list.status_code, 200)
                        rep_id = next(r["id"] for r in r_list.json()["reports"] if r["lecture_occurrence_id"] == oid)

                        r_rev = client.post(f"/api/exception-reports/{rep_id}/review", json={"review_status": "confirmed", "review_note": "Verified"})
                        self.assertEqual(r_rev.status_code, 200)
                        self.assertEqual(r_rev.json()["review_status"], "confirmed")

                        for ext in ("pdf", "csv", "json"):
                            dl = client.get(f"/api/exception-reports/{rep_id}/download.{ext}")
                            self.assertEqual(dl.status_code, 200)
                            self.assertGreater(len(dl.content), 20)
                finally:
                    server.ROOT = orig_root
        finally:
            ClassroomRepository().delete_classroom(cid)

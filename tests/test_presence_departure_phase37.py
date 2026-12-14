from __future__ import annotations

from datetime import datetime, timedelta
import os
import unittest
import uuid

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.punctuality import LecturePunctualityEngine, ScheduledLectureMonitor


class _MockLiveFeed:
    active = False

    def __init__(self) -> None:
        self.started_url = None

    def start(self, sid: str, **kwargs):
        self.active = True
        self.started_url = kwargs.get("stream_url")
        return {"active": True}

    def stop(self, sid: str):
        self.active = False
        return {"lifecycle": "COMPLETED"}

    def disconnect(self):
        self.active = False
        return {"connection_state": "disconnected"}


class _MockIdle:
    active = False
    worker = None


class PresenceDeparturePhase37Tests(unittest.TestCase):
    def _create_occ(self, *, stream_url: str | None = None, cred_ref: str | None = None) -> tuple[str, str, datetime]:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room = cls_repo.create_classroom(
            room_code=f"P37-{uuid.uuid4().hex[:6]}",
            department="CS",
            camera_label="Cam",
            camera_stream_url=stream_url,
            camera_credential_ref=cred_ref,
        )
        cid = room["id"]
        cls_repo.save_calibration(
            cid,
            {
                "schema_version": 2,
                "camera_id": cid,
                "calibration_id": "cal-p37",
                "overlaps": [],
                "teaching_zone": [[0.05, 0.05], [0.6, 0.05], [0.6, 0.85], [0.05, 0.85]],
                "entry_exit_doorway": [[0.7, 0.05], [0.95, 0.05], [0.95, 0.85], [0.7, 0.85]],
            },
        )
        sched = tt_repo.create_schedule(
            classroom_id=cid,
            subject="Operating Systems",
            assigned_faculty="Dr. M. Verma",
            schedule_kind="dated",
            schedule_date="2026-12-22",
            start_time="10:00",
            end_time="11:00",
            timezone_name="UTC",
        )
        occ = sched["occurrence"]
        return cid, occ["id"], datetime.fromisoformat(occ["scheduled_start_at"])

    def test_multiple_departures_returns_early_end_and_deduplication(self) -> None:
        cid, oid, start = self._create_occ()
        try:
            eng = LecturePunctualityEngine()
            teach_det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            door_det = [{"box_xyxy": [480.0, 60.0, 560.0, 260.0], "confidence": 0.88}]

            # Arrive on time (+60s), present until +1000s
            eng.record_observation(oid, observed_at=start + timedelta(seconds=60), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=60.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1000), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=940.0)

            # Brief 2s occlusion does NOT trigger departure
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1002), observation_state="none", candidate_count=0, step_seconds=2.0)

            # Doorway + 4s absence -> departure:1
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1010), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=8.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1011), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1015), observation_state="none", candidate_count=0, step_seconds=4.0)

            # Return #1 (+1200s) -> return:1
            eng.record_observation(oid, observed_at=start + timedelta(seconds=1200), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=185.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2000), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=800.0)

            # Doorway + absence -> departure:2 at +2011s, return:2 at +2200s, final departure:3 at +2900s (>300s before 3600s end)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2010), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=10.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2011), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2015), observation_state="none", candidate_count=0, step_seconds=4.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2200), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=185.0)

            # Final departure at +2900s (700s before 3600s end > 300s end_grace)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2900), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=door_det, frame_width=640, frame_height=360, step_seconds=700.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2901), observation_state="none", candidate_count=0, step_seconds=1.0)
            eng.record_observation(oid, observed_at=start + timedelta(seconds=2905), observation_state="none", candidate_count=0, step_seconds=4.0)

            fin1 = eng.finalize_occurrence(oid, finalized_at=start + timedelta(seconds=3600))
            fin2 = eng.finalize_occurrence(oid, finalized_at=start + timedelta(seconds=3600))
            self.assertEqual(fin1["early_end_status"], "ended_early")
            self.assertEqual(fin1["lecture_status"], "ended_early")
            keys = [e["event_key"] for e in fin2["events"]]
            self.assertIn("departure:1", keys)
            self.assertIn("return:1", keys)
            self.assertIn("departure:2", keys)
            self.assertIn("return:2", keys)
            self.assertIn("departure:3", keys)
            self.assertIn("early_end", keys)
            self.assertEqual(len(keys), len(set(keys)))
        finally:
            ClassroomRepository().delete_classroom(cid)

    def test_75_percent_boundary_and_unknown_coverage(self) -> None:
        cid1, oid1, start1 = self._create_occ()
        cid2, oid2, start2 = self._create_occ()
        try:
            eng = LecturePunctualityEngine()
            teach_det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]

            # Exactly 2700s / 3600s = 75.0% -> YES
            eng.record_observation(oid1, observed_at=start1 + timedelta(seconds=2700), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=2700.0)
            st1 = eng.finalize_occurrence(oid1, finalized_at=start1 + timedelta(seconds=3600))
            self.assertEqual(st1["presence_ratio"], 0.75)
            self.assertEqual(st1["criterion_75_status"], "YES")

            # 2400s present (66.7%) + 1200s no_data (33.3%) -> upper=1.0 -> PENDING / UNCERTAIN
            eng.record_observation(oid2, observed_at=start2 + timedelta(seconds=2400), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=teach_det, frame_width=640, frame_height=360, step_seconds=2400.0)
            eng.record_observation(oid2, observed_at=start2 + timedelta(seconds=3600), camera_health="no_data", observation_state="no_data", step_seconds=1200.0)
            st2 = eng.finalize_occurrence(oid2, finalized_at=start2 + timedelta(seconds=3600))
            self.assertEqual(st2["criterion_75_status"], "PENDING / UNCERTAIN")
            self.assertEqual(st2["presence_ratio_upper"], 1.0)
            self.assertNotIn("departure:1", [e["event_key"] for e in st2["events"]])
        finally:
            ClassroomRepository().delete_classroom(cid1)
            ClassroomRepository().delete_classroom(cid2)

    def test_scheduled_monitor_resolves_credential_ref_securely(self) -> None:
        cred_ref = f"TEST_{uuid.uuid4().hex[:6].upper()}"
        cid, oid, start = self._create_occ(stream_url="rtsp://operator:mysecret@127.0.0.1:8554/classroom", cred_ref=cred_ref)
        env_key = f"CLASSPULSE_CAM_CRED_{cred_ref}"
        os.environ[env_key] = "operator:mysecret"
        try:
            room = ClassroomRepository().get_classroom(cid)
            self.assertNotIn("mysecret", str(room))
            lf = _MockLiveFeed()
            mon = ScheduledLectureMonitor(
                live_feed=lf,
                webcam=_MockIdle(),
                monitor=_MockIdle(),
                now_fn=lambda: start + timedelta(seconds=10),
            )
            mon.tick()
            self.assertTrue(lf.active)
            self.assertEqual(lf.started_url, "rtsp://operator:mysecret@127.0.0.1:8554/classroom")
        finally:
            os.environ.pop(env_key, None)
            ClassroomRepository().delete_classroom(cid)

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
import uuid

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.punctuality import LecturePunctualityEngine, ScheduledLectureMonitor
from classpulse.repositories import StudioRepository


class _MockLiveFeed:
    active = False

    def __init__(self) -> None:
        self.started_args = None
        self.stopped_sid = None

    def start(self, sid: str, **kwargs):
        StudioRepository().create_analysis(sid, None, source_type="live_feed",
                                           lecture_occurrence_id=kwargs["lecture_occurrence_id"])
        self.active = True
        self.started_args = (sid, kwargs)
        return {"active": True}

    def stop(self, sid: str, **kwargs):
        self.active = False
        self.stopped_sid = sid
        return {"lifecycle": "COMPLETED"}

    def disconnect(self):
        self.active = False
        return {"connection_state": "disconnected"}


class _MockIdle:
    active = False
    worker = None


class PunctualityPhase36Tests(unittest.TestCase):
    def _create_occurrence(self, *, stream_url: str | None = None) -> tuple[str, str, datetime]:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room = cls_repo.create_classroom(
            room_code=f"P36-{uuid.uuid4().hex[:6]}",
            department="CS",
            camera_label="Cam",
            camera_stream_url=stream_url,
        )
        cid = room["id"]
        cls_repo.save_calibration(
            cid,
            {
                "schema_version": 2,
                "camera_id": cid,
                "calibration_id": "cal-p36",
                "overlaps": [],
                "teaching_zone": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.8], [0.1, 0.8]],
                "entry_exit_doorway": [[0.7, 0.1], [0.95, 0.1], [0.95, 0.8], [0.7, 0.8]],
            },
        )
        sched = tt_repo.create_schedule(
            classroom_id=cid,
            subject="Systems",
            assigned_faculty="Dr. K. Rao",
            schedule_kind="dated",
            schedule_date="2026-12-20",
            start_time="09:00",
            end_time="10:00",
            timezone_name="UTC",
        )
        occ = sched["occurrence"]
        return cid, occ["id"], datetime.fromisoformat(occ["scheduled_start_at"])

    def test_on_time_arrival_and_idempotent_events(self) -> None:
        cid, oid, start = self._create_occurrence()
        try:
            eng = LecturePunctualityEngine()
            det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            st1 = eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=120),
                observation_state="candidate_uncertain",
                role_confirmed=False,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            self.assertEqual(st1["lecture_status"], "awaiting_arrival")
            self.assertIsNotNone(st1["first_observed_at"])
            self.assertIsNone(st1["role_confirmed_at"])

            st2 = eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=150),
                observation_state="teacher_selected",
                role_confirmed=True,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            self.assertEqual(st2["lecture_status"], "on_time")
            self.assertEqual(st2["delay_seconds"], 120.0)
            self.assertNotEqual(st2["first_observed_at"], st2["role_confirmed_at"])

            # Repeated polling/reconnect must not duplicate events
            st3 = eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=180),
                observation_state="teacher_selected",
                role_confirmed=True,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            types = [e["event_type"] for e in st3["events"]]
            self.assertEqual(len(types), len(set(types)))
            self.assertIn("on_time_start", types)
        finally:
            ClassroomRepository().delete_classroom(cid)

    def test_late_start_within_15_minutes(self) -> None:
        cid, oid, start = self._create_occurrence()
        try:
            eng = LecturePunctualityEngine()
            det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=420),
                observation_state="candidate_uncertain",
                role_confirmed=False,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            st = eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=450),
                observation_state="teacher_selected",
                role_confirmed=True,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            self.assertEqual(st["lecture_status"], "late_start")
            self.assertEqual(st["delay_seconds"], 420.0)
        finally:
            ClassroomRepository().delete_classroom(cid)

    def test_unattended_cutoff_and_subsequent_arrival_preserved(self) -> None:
        cid, oid, start = self._create_occurrence()
        try:
            eng = LecturePunctualityEngine()
            eng.record_observation(oid, observed_at=start + timedelta(seconds=60), observation_state="none", candidate_count=0)
            st_cutoff = eng.record_observation(oid, observed_at=start + timedelta(seconds=905), observation_state="none", candidate_count=0)
            self.assertEqual(st_cutoff["lecture_status"], "unattended_cutoff")

            det = [{"box_xyxy": [100.0, 60.0, 220.0, 260.0], "confidence": 0.9}]
            st_sub = eng.record_observation(
                oid,
                observed_at=start + timedelta(seconds=1200),
                observation_state="teacher_selected",
                role_confirmed=True,
                candidate_count=1,
                detections=det,
                frame_width=640,
                frame_height=360,
            )
            self.assertEqual(st_sub["lecture_status"], "late_arrival_after_cutoff")
            self.assertIsNotNone(st_sub["subsequent_arrival_at"])
            types = [e["event_type"] for e in st_sub["events"]]
            self.assertIn("unattended_cutoff", types)
            self.assertIn("subsequent_arrival", types)
        finally:
            ClassroomRepository().delete_classroom(cid)

    def test_camera_no_data_not_treated_as_unattended(self) -> None:
        cid, oid, start = self._create_occurrence()
        try:
            eng = LecturePunctualityEngine()
            eng.record_observation(oid, observed_at=start + timedelta(seconds=60), camera_health="no_data", observation_state="no_data")
            st = eng.record_observation(oid, observed_at=start + timedelta(seconds=905), camera_health="no_data", observation_state="no_data")
            self.assertEqual(st["lecture_status"], "no_data")
            self.assertNotIn("unattended_cutoff", [e["event_type"] for e in st["events"]])
        finally:
            ClassroomRepository().delete_classroom(cid)

    def test_scheduled_monitor_auto_starts_and_stops_with_accelerated_clock(self) -> None:
        cid, oid, start = self._create_occurrence(stream_url="rtsp://127.0.0.1:8554/classroom")
        try:
            clock = {"now": start + timedelta(seconds=5)}
            lf = _MockLiveFeed()
            sched_mon = ScheduledLectureMonitor(
                live_feed=lf,
                webcam=_MockIdle(),
                monitor=_MockIdle(),
                now_fn=lambda: clock["now"],
            )
            sched_mon.tick()
            self.assertEqual(sched_mon.active_occurrence_id, oid)
            self.assertTrue(lf.active)

            clock["now"] = start + timedelta(minutes=65)
            sched_mon.tick()
            self.assertIsNone(sched_mon.active_occurrence_id)
            self.assertFalse(lf.active)
            status = LecturePunctualityEngine().get_occurrence_status(oid)
            self.assertIsNotNone(status)
            assert status is not None
            self.assertTrue(any(event["event_type"] == "lecture_ended" for event in status["events"]))
        finally:
            ClassroomRepository().delete_classroom(cid)

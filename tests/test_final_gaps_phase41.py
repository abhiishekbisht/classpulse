from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest
import uuid

import cv2
import numpy as np

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.detectors import Frame
from classpulse.exception_reports import ExceptionReportRepository
from classpulse.frame_folder import import_frame_folder, natural_frame_key
from classpulse.live_feed import LiveFeedManager
from classpulse.policy import Policy
from classpulse.progressive import PreviewChannel
from classpulse.punctuality import LecturePunctualityEngine, ScheduledLectureMonitor
from classpulse.webcam import WebcamInferenceManager


class _MockIdle:
    active = False
    worker = None


class FinalGapsPhase41Tests(unittest.TestCase):
    def test_90_70_confidence_bands_and_natural_frame_folder_import(self) -> None:
        # 1. Natural ordering check
        paths = [Path("frame_10.jpg"), Path("frame_2.jpg"), Path("frame_1.jpg")]
        self.assertEqual([p.name for p in sorted(paths, key=natural_frame_key)], ["frame_1.jpg", "frame_2.jpg", "frame_10.jpg"])

        # 2. PreviewChannel renders without error with 90/70 bands + separate role tags
        ch = PreviewChannel("band-test", "live")
        img = np.zeros((180, 320, 3), dtype=np.uint8)
        obs = {
            "seq": 0,
            "source_video_seconds": 0.2,
            "detections": [
                {"track_id": "T1", "box_xyxy": [10, 10, 60, 120], "confidence": 0.94, "role_confirmed": False},
                {"track_id": "T2", "box_xyxy": [70, 10, 120, 120], "confidence": 0.78, "role_confirmed": True},
                {"track_id": "T3", "box_xyxy": [130, 10, 180, 120], "confidence": 0.55, "role_confirmed": False},
                {"track_id": None, "box_xyxy": [190, 10, 240, 120], "confidence": 0.85, "kind": "other_person"},
            ],
        }
        ch.publish(Frame(0, 0.2, img), obs, 1.0)
        ch.finish("COMPLETED")
        assert ch.latest is not None
        jpeg = ch.latest["jpeg"]
        assert isinstance(jpeg, str)
        self.assertTrue(jpeg.startswith("data:image/jpeg;base64,"))

        # 3. Extracted frame-folder import
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = root / "frames_src"
            folder.mkdir()
            salt = uuid.uuid4().bytes[:3]
            for idx in (1, 2, 10):
                frame = np.full((96, 160, 3), idx * 10, dtype=np.uint8)
                frame[0, 0] = list(salt)
                cv2.imwrite(str(folder / f"frame_{idx}.jpg"), frame)

            imported = import_frame_folder(root, folder, fps=5.0, local_test_permitted=True)
            self.assertEqual(imported["frame_count"], 3)
            self.assertEqual(imported["fps"], 5.0)
            self.assertEqual(imported["ordered_first_frame"], "frame_1.jpg")
            self.assertEqual(imported["ordered_last_frame"], "frame_10.jpg")
            self.assertEqual(imported["processing_status"], "validated")

    def test_exact_production_policy_boundaries(self) -> None:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        cids: list[str] = []
        try:
            def mk_occ(date_str: str) -> tuple[str, datetime]:
                r = cls_repo.create_classroom(room_code=f"POL-{uuid.uuid4().hex[:6]}", department="CS", camera_label="Cam")
                cids.append(r["id"])
                s = tt_repo.create_schedule(
                    classroom_id=r["id"], subject="Policy", assigned_faculty="Dr. P",
                    schedule_kind="dated", schedule_date=date_str, start_time="09:00", end_time="10:00", timezone_name="UTC",
                )
                return s["occurrence"]["id"], datetime.fromisoformat(s["occurrence"]["scheduled_start_at"])

            eng = LecturePunctualityEngine(policy=Policy(duration=3600, grace=300, attendance_deadline=900, end_grace=300, minimum_ratio=0.75))
            det = [{"box_xyxy": [100.0, 50.0, 200.0, 250.0], "confidence": 0.9}]

            # Exact 300s -> on_time; 301s -> late_start
            o1, s1 = mk_occ("2026-12-01")
            self.assertEqual(eng.record_observation(o1, observed_at=s1 + timedelta(seconds=300), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=det, frame_width=640, frame_height=360, step_seconds=300.0)["lecture_status"], "on_time")

            o2, s2 = mk_occ("2026-12-02")
            self.assertEqual(eng.record_observation(o2, observed_at=s2 + timedelta(seconds=301), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=det, frame_width=640, frame_height=360, step_seconds=301.0)["lecture_status"], "late_start")

            # Exact 900s -> late_start; 901s without arrival -> unattended_cutoff
            o3, s3 = mk_occ("2026-12-03")
            self.assertEqual(eng.record_observation(o3, observed_at=s3 + timedelta(seconds=900), observation_state="teacher_selected", role_confirmed=True, candidate_count=1, detections=det, frame_width=640, frame_height=360, step_seconds=900.0)["lecture_status"], "late_start")

            o4, s4 = mk_occ("2026-12-04")
            self.assertEqual(eng.record_observation(o4, observed_at=s4 + timedelta(seconds=901), observation_state="none", candidate_count=0, step_seconds=901.0)["lecture_status"], "unattended_cutoff")
        finally:
            for cid in cids:
                cls_repo.delete_classroom(cid)

    def test_scheduled_rtsp_monitor_real_stream_smoke(self) -> None:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        now = datetime.now(timezone.utc)
        start = now - timedelta(seconds=10)
        end = now + timedelta(seconds=300)
        room = cls_repo.create_classroom(
            room_code=f"RTSP-{uuid.uuid4().hex[:6]}",
            department="CS",
            camera_label="RTSP Live",
            camera_stream_url="rtsp://127.0.0.1:8554/classroom",
        )
        cid = room["id"]
        try:
            # Create occurrence spanning [now-10s, now+300s]
            sched = tt_repo.create_schedule(
                classroom_id=cid,
                subject="Live Scheduled RTSP",
                assigned_faculty="Dr. Live",
                schedule_kind="dated",
                schedule_date=now.date().isoformat(),
                start_time=start.strftime("%H:%M"),
                end_time=(end + timedelta(minutes=2)).strftime("%H:%M"),
                timezone_name="UTC",
            )
            oid = sched["occurrence"]["id"]
            lf = LiveFeedManager(Path(__file__).resolve().parents[1], WebcamInferenceManager(Path(__file__).resolve().parents[1]))
            mon = ScheduledLectureMonitor(live_feed=lf, webcam=_MockIdle(), monitor=_MockIdle(), now_fn=lambda: datetime.now(timezone.utc))
            mon.tick()
            self.assertEqual(mon.active_occurrence_id, oid)
            self.assertTrue(lf.active)
            time.sleep(2.5)
            st = lf.status()
            self.assertEqual(st["connection_state"], "connected")
            lf.stop(mon.active_session_id)
            lf.disconnect()
        finally:
            cls_repo.delete_classroom(cid)

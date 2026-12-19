from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest
import uuid

from classpulse.classroom_timetable import ClassroomRepository, TimetableRepository
from classpulse.core.config import teacher_tier
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.punctuality import PunctualityStateMachine


def _sim(segments, *, duration_min: int = 60, on_report=None):
    t0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
    t_end = t0 + timedelta(minutes=duration_min)
    sm = PunctualityStateMachine(
        scheduled_start=t0,
        scheduled_end=t_end,
        room_code="B101",
        subject="Machine Learning",
        faculty_name="Prof. AB",
        session_id="acc12345",
        on_report=on_report,
    )
    for seg in segments:
        s0, s1, present, cam_ok = seg[:4]
        kw = seg[4] if len(seg) > 4 else {}
        for sec in range(s0, s1):
            sm.step(
                t0 + timedelta(seconds=sec),
                present,
                confidence=kw.get("conf", 0.91 if present else 0.0),
                camera_ok=cam_ok,
                track_id=kw.get("track_id"),
                evidence_frame_url=kw.get("ev"),
                neural_detected=kw.get("neural_detected", True),
            )
    return sm, sm.finalize(t_end), t0, t_end


class OfficialRequirementsAcceptanceTests(unittest.TestCase):
    def test_01_arrival_exact_five_minutes(self) -> None:
        _, out, _, _ = _sim([(0, 300, False, True), (300, 3600, True, True)])
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["reports"], [])

    def test_02_arrival_one_second_after_grace(self) -> None:
        _, out, _, _ = _sim([(0, 301, False, True), (301, 3600, True, True)])
        self.assertEqual(out["start_status"], "Late start")
        self.assertEqual(len(out["reports"]), 1)
        self.assertEqual(out["reports"][0]["late_minutes"], 5.0)

    def test_03_arrival_exact_fifteen_minutes(self) -> None:
        _, out, _, _ = _sim([(0, 900, False, True), (900, 3600, True, True)])
        self.assertEqual(out["start_status"], "Late start")
        self.assertEqual(out["reports"][0]["late_minutes"], 15.0)

    def test_04_arrival_after_fifteen_minutes(self) -> None:
        _, out, _, _ = _sim([(0, 901, False, True), (901, 3600, True, True)])
        self.assertEqual(out["start_status"], "Not attended")
        self.assertIsNotNone(out["reports"][0].get("subsequent_arrival_at"))

    def test_05_enter_within_grace_confirmed_after(self) -> None:
        # Enters at 09:04:58 (298s), confirmed at 09:05:08 (308s) -> Started on time
        _, out, _, _ = _sim([(0, 298, False, True), (298, 3600, True, True)])
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["reports"], [])

    def test_06_delayed_recognition_with_recoverable_track_history(self) -> None:
        t0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
        sm = PunctualityStateMachine(
            scheduled_start=t0,
            scheduled_end=t0 + timedelta(minutes=60),
            room_code="B101",
            subject="ML",
            faculty_name="Prof. AB",
            session_id="rec1",
        )
        # Earliest supported frame of T1 at 290s, brief 2s gap, then 10s streak at 295..305s
        for s in range(0, 290):
            sm.step(t0 + timedelta(seconds=s), False)
        sm.step(t0 + timedelta(seconds=290), True, 0.85, track_id="T1", evidence_frame_url="/evidence/rec1/arr.jpg")
        sm.step(t0 + timedelta(seconds=291), False)
        for s in range(295, 310):
            sm.step(t0 + timedelta(seconds=s), True, 0.88, track_id="T1")
        out = sm.finalize(t0 + timedelta(minutes=60))
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["first_supported_appearance_at"], (t0 + timedelta(seconds=290)).isoformat())
        self.assertEqual(out["arrival_evidence_url"], "/evidence/rec1/arr.jpg")

    def test_07_delayed_recognition_without_earlier_evidence_does_not_backdate(self) -> None:
        _, out, t0, _ = _sim([(0, 420, False, True), (420, 3600, True, True)])
        self.assertEqual(out["estimated_arrival_at"], (t0 + timedelta(seconds=420)).isoformat())
        self.assertFalse(out["arrival_before_recording_possible"])

    def test_08_temporary_occlusion_no_false_departure(self) -> None:
        _, out, _, _ = _sim([(0, 1200, True, True), (1200, 1250, False, True), (1250, 3600, True, True)])
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertEqual(out["reports"], [])

    def test_09_sitting_teacher_retains_role(self) -> None:
        intel = TeacherIntelligence(config=RoleIntelligenceConfig(mode="adaptive_v2", role_continuity_hold_seconds=5.0))
        # Confirm teacher standing
        dec = None
        for t in (1.0, 2.0, 3.0):
            dec = intel.update(t, [CandidateEvidence("T1", t, 0.85, teaching_zone=True, posture_label="standing")])
        assert dec is not None
        self.assertEqual(dec.status, "teacher_selected")
        # Teacher sits with lower score -> should retain T1
        dec2 = intel.update(4.0, [CandidateEvidence("T1", 4.0, 0.55, teaching_zone=False, posture_label="seated")])
        self.assertEqual(dec2.status, "teacher_selected")
        self.assertEqual(dec2.track_id, "T1")

    def test_10_standing_student_not_confirmed_as_teacher(self) -> None:
        intel = TeacherIntelligence(config=RoleIntelligenceConfig(mode="adaptive_v2", minimum_confidence=0.45))
        dec = intel.update(1.0, [CandidateEvidence("S1", 1.0, 0.10, teaching_zone=True, posture_label="standing")])
        self.assertNotEqual(dec.status, "teacher_selected")

    def test_11_tracking_id_switch_without_false_transfer(self) -> None:
        intel = TeacherIntelligence(config=RoleIntelligenceConfig(mode="adaptive_v2", role_continuity_hold_seconds=5.0))
        for t in (1.0, 2.0, 3.0):
            intel.update(t, [CandidateEvidence("T1", t, 0.90, teaching_zone=True)])
        dec = intel.update(4.0, [CandidateEvidence("T1", 4.0, 0.82), CandidateEvidence("T2", 4.0, 0.80)])
        self.assertEqual(dec.track_id, "T1")

    def test_12_departure_exact_five_minutes_before_end(self) -> None:
        _, out, _, _ = _sim([(0, 3300, True, True), (3300, 3600, False, True)])
        self.assertEqual(out["end_status"], "Ended on time")

    def test_13_departure_one_second_before_end_boundary(self) -> None:
        _, out, _, _ = _sim([(0, 3299, True, True), (3299, 3600, False, True)])
        self.assertEqual(out["end_status"], "Ended early")
        self.assertEqual(out["reports"][0]["report_type"], "early_end")

    def test_14_early_departure_followed_by_return(self) -> None:
        _, out, _, _ = _sim([(0, 1500, True, True), (1500, 1800, False, True), (1800, 3600, True, True)])
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertEqual(len(out["reports"]), 1)
        self.assertIsNotNone(out["reports"][0]["returned_at"])

    def test_15_multiple_presence_intervals(self) -> None:
        _, out, _, _ = _sim([
            (0, 1000, True, True),
            (1000, 1200, False, True),
            (1200, 2200, True, True),
            (2200, 2400, False, True),
            (2400, 3600, True, True),
        ])
        self.assertEqual(out["present_minutes"], 53.3)

    def test_16_exactly_75_percent_presence(self) -> None:
        _, out, _, _ = _sim([(0, 2700, True, True), (2700, 3600, False, True)])
        self.assertEqual(out["present_pct"], 75.0)
        self.assertTrue(out["reached_75_pct"])
        self.assertEqual(out["criterion_75_status"], "YES")

    def test_17_missing_footage_undetermined_75_pct(self) -> None:
        _, out, _, _ = _sim([(0, 2400, True, True), (2400, 3600, None, False)])
        self.assertEqual(out["criterion_75_status"], "UNDETERMINED")
        self.assertEqual(out["no_data_minutes"], 20.0)

    def test_18_camera_disconnection_and_reconnection(self) -> None:
        _, out, _, _ = _sim([(0, 100, None, False), (100, 3600, True, True)])
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["end_status"], "Ended on time")

    def test_19_official_confidence_colour_boundaries(self) -> None:
        tier = teacher_tier(0.90)
        assert tier is not None
        self.assertEqual(tier["hex"], "#1f9d55")
        tier = teacher_tier(0.899)
        assert tier is not None
        self.assertEqual(tier["hex"], "#f2b01e")
        tier = teacher_tier(0.70)
        assert tier is not None
        self.assertEqual(tier["hex"], "#f2b01e")
        tier = teacher_tier(0.699)
        assert tier is not None
        self.assertEqual(tier["hex"], "#d62839")

    def test_20_na_confidence_when_no_teacher_detected(self) -> None:
        self.assertIsNone(teacher_tier(None))
        t0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
        sm = PunctualityStateMachine(
            scheduled_start=t0,
            scheduled_end=t0 + timedelta(minutes=60),
            room_code="B101",
            subject="ML",
            faculty_name="Prof. AB",
        )
        sm.step(t0, True, None, neural_detected=False)
        self.assertIsNone(sm._obs_history[-1]["conf"])

    def test_21_no_duplicate_reports(self) -> None:
        emitted = []
        _, out, _, _ = _sim([(0, 420, False, True), (420, 3600, True, True)], on_report=emitted.append)
        self.assertEqual(len(out["reports"]), 1)
        self.assertEqual(len(emitted), 1)

    def test_22_report_correction_around_confirmation_boundary(self) -> None:
        t0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
        sm = PunctualityStateMachine(
            scheduled_start=t0,
            scheduled_end=t0 + timedelta(minutes=60),
            room_code="B101",
            subject="ML",
            faculty_name="Prof. AB",
            session_id="corr1",
        )
        # Early frame at 895s, brief miss across 900s -> emits Not attended at 900s, then confirms at 906s
        for s in range(0, 895):
            sm.step(t0 + timedelta(seconds=s), False)
        sm.step(t0 + timedelta(seconds=895), True, 0.85, track_id="T1", evidence_frame_url="/evidence/corr1/e.jpg")
        for s in range(896, 902):
            sm.step(t0 + timedelta(seconds=s), False)
        self.assertEqual(sm.reports["class_start"]["original_status"] if "original_status" in sm.reports["class_start"] else sm.reports["class_start"]["status"], "Not attended")
        for s in range(902, 915):
            sm.step(t0 + timedelta(seconds=s), True, 0.88, track_id="T1")
        rep = sm.reports["class_start"]
        self.assertEqual(rep["original_status"], "Not attended")
        self.assertEqual(rep["corrected_status"], "Late start")
        self.assertIsNotNone(rep["corrected_at"])

    def test_23_original_arrival_and_departure_evidence_preserved(self) -> None:
        _, out, _, _ = _sim([
            (0, 420, False, True),
            (420, 2700, True, True, {"ev": "/evidence/s1/arr.jpg"}),
            (2700, 3600, False, True, {"ev": "/evidence/s1/dep.jpg"}),
        ])
        self.assertEqual(out["arrival_evidence_url"], "/evidence/s1/arr.jpg")
        self.assertEqual(out["reports"][1]["evidence_frame_url"], "/evidence/s1/dep.jpg")

    def test_24_calibration_persistence(self) -> None:
        repo = ClassroomRepository()
        room = repo.create_classroom(room_code=f"ACC-{uuid.uuid4().hex[:6]}", department="CS", camera_label="Cam1")
        try:
            cal = {"schema_version": 2, "camera_id": room["id"], "calibration_id": "cal-acc", "teaching_zone": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]}
            repo.save_calibration(room["id"], cal)
            loaded = repo.get_classroom(room["id"])
            assert loaded is not None
            self.assertEqual(loaded["calibration"]["teaching_zone"], cal["teaching_zone"])
        finally:
            repo.delete_classroom(room["id"])

    def test_25_lecture_scheduling_persistence(self) -> None:
        cls_repo = ClassroomRepository()
        tt_repo = TimetableRepository()
        room = cls_repo.create_classroom(room_code=f"SCH-{uuid.uuid4().hex[:6]}", department="CS", camera_label="Cam2")
        try:
            sched = tt_repo.create_schedule(
                classroom_id=room["id"],
                subject="Algorithms",
                assigned_faculty="Dr. Rao",
                schedule_kind="dated",
                schedule_date="2026-12-20",
                start_time="09:00",
                end_time="10:00",
                timezone_name="UTC",
            )
            loaded = tt_repo.list_occurrences()
            self.assertTrue(any(o["id"] == sched["occurrence"]["id"] for o in loaded))
        finally:
            cls_repo.delete_classroom(room["id"])

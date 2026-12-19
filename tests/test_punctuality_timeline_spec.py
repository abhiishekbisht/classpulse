from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client

from classpulse.core.config import SECONDARY_HEX, TEACHER_TIERS, load_classpulse_config, teacher_tier
from classpulse.punctuality import PunctualityStateMachine
import classpulse.server as server


def _run_sim(
    segments: list[tuple[int, int, bool | None, bool]],
    duration_min: int = 60,
) -> tuple[PunctualityStateMachine, dict]:
    """Run per-second simulation over (start_sec, end_sec, teacher_present, camera_ok) segments."""
    t0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
    t_end = t0 + timedelta(minutes=duration_min)
    sm = PunctualityStateMachine(
        scheduled_start=t0,
        scheduled_end=t_end,
        room_code="B101",
        subject="Machine Learning",
        faculty_name="Prof. AB",
        session_id="test1234",
    )
    for s0, s1, present, cam_ok in segments:
        for sec in range(s0, s1):
            sm.step(
                t0 + timedelta(seconds=sec),
                present,
                confidence=0.88 if present else 0.0,
                camera_ok=cam_ok,
            )
    return sm, sm.finalize(t_end)


class PunctualityTimelineSpecTests(unittest.TestCase):
    def test_config_and_tiers(self) -> None:
        cfg = load_classpulse_config()
        self.assertEqual(cfg["presence"]["teacher_present_conf"], 0.50)
        self.assertEqual(cfg["presence"]["arrival_confirm_sec"], 10.0)
        self.assertEqual(cfg["presence"]["departure_confirm_sec"], 120.0)
        self.assertEqual(cfg["presence"]["role_release_sec"], 5.0)
        self.assertEqual(cfg["presence"]["no_data_after_sec"], 60.0)
        self.assertEqual(cfg["punctuality"]["on_time_grace_min"], 5.0)
        self.assertEqual(cfg["punctuality"]["not_attended_after_min"], 15.0)
        self.assertEqual(cfg["punctuality"]["early_end_cutoff_min"], 5.0)
        self.assertEqual(cfg["punctuality"]["presence_criterion"], 0.75)

        tier = teacher_tier(0.95)
        assert tier is not None
        self.assertEqual(tier["hex"], "#1f9d55")
        tier = teacher_tier(0.80)
        assert tier is not None
        self.assertEqual(tier["hex"], "#f2b01e")
        tier = teacher_tier(0.55)
        assert tier is not None
        self.assertEqual(tier["hex"], "#d62839")
        self.assertEqual(SECONDARY_HEX, "#8a94a6")
        self.assertEqual(len(TEACHER_TIERS), 3)

    def test_1_on_time_arrival(self) -> None:
        _, out = _run_sim([(0, 120, False, True), (120, 3600, True, True)])
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertTrue(out["reached_75_pct"])
        self.assertEqual(out["reports"], [])

    def test_2_late_start(self) -> None:
        _, out = _run_sim([(0, 420, False, True), (420, 3600, True, True)])
        self.assertEqual(out["start_status"], "Late start")
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertEqual(len(out["reports"]), 1)
        rep = out["reports"][0]
        self.assertEqual(rep["report_type"], "class_start")
        self.assertEqual(rep["late_minutes"], 7.0)

    def test_3_unattended_lecture(self) -> None:
        _, out = _run_sim([(0, 1000, False, True)])
        self.assertEqual(out["start_status"], "Not attended")
        self.assertEqual(len(out["reports"]), 1)
        self.assertEqual(out["reports"][0]["actual_start"], "Not attended")

    def test_4_unattended_with_subsequent_arrival(self) -> None:
        _, out = _run_sim([(0, 1200, False, True), (1200, 3600, True, True)])
        self.assertEqual(out["start_status"], "Not attended")
        self.assertEqual(len(out["reports"]), 1)
        self.assertIsNotNone(out["reports"][0].get("subsequent_arrival_at"))

    def test_5_early_end_without_return(self) -> None:
        _, out = _run_sim([(0, 2700, True, True), (2700, 3600, False, True)])
        self.assertEqual(out["start_status"], "Started on time")
        self.assertEqual(out["end_status"], "Ended early")
        self.assertEqual(len(out["reports"]), 1)
        rep = out["reports"][0]
        self.assertEqual(rep["report_type"], "early_end")
        self.assertEqual(rep["left_early_minutes"], 15.0)
        self.assertIsNone(rep["returned_at"])

    def test_6_temporary_departure_and_return_updates_same_report(self) -> None:
        _, out = _run_sim([
            (0, 1500, True, True),
            (1500, 1800, False, True),
            (1800, 3600, True, True),
        ])
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertEqual(len(out["reports"]), 1)
        rep = out["reports"][0]
        self.assertEqual(rep["report_type"], "early_end")
        self.assertFalse(rep["ended_early"])
        self.assertIsNotNone(rep["returned_at"])
        self.assertEqual(rep["status"], "Early departure (returned)")

    def test_7_brief_occlusion_does_not_trigger_departure(self) -> None:
        _, out = _run_sim([
            (0, 1000, True, True),
            (1000, 1045, False, True),
            (1045, 3600, True, True),
        ])
        self.assertEqual(out["end_status"], "Ended on time")
        self.assertEqual(out["reports"], [])

    def test_8_camera_no_data_over_60s(self) -> None:
        _, out = _run_sim([(0, 90, None, False)])
        self.assertEqual(out["start_status"], "No data")
        self.assertEqual(out["reports"], [])

    def test_new_report_endpoints_available(self) -> None:
        client = make_authenticated_client(server.app)
        try:
            r1 = client.get("/api/reports/class-start")
            r2 = client.get("/api/reports/early-end")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertIn("reports", r1.json())
            self.assertIn("reports", r2.json())
        finally:
            clear_auth_overrides(server.app)

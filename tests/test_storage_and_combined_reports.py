"""Tests for repaired Data & Storage Management and combined Class Start + Early End fixtures."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from classpulse.canonical_reports import evaluate_class_start, evaluate_early_end
from classpulse.data_management import _safe_delete_children, clear_all_analysis_data


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 18, hour, minute, 0, tzinfo=timezone.utc)


def test_combined_0900_0955_class_start_and_early_end_fixture() -> None:
    """Section 42: arrives 09:08, leaves 09:30, returns 09:35, leaves finally 09:48."""
    s0, e0 = _dt(9, 0), _dt(9, 55)
    timeline = [
        {"start": 0.0, "end": 480.0, "state": "absent"},       # 09:00-09:08 (8 min absent)
        {"start": 480.0, "end": 1800.0, "state": "present"},   # 09:08-09:30 (22 min present)
        {"start": 1800.0, "end": 2100.0, "state": "absent"},   # 09:30-09:35 (5 min temp absent)
        {"start": 2100.0, "end": 2880.0, "state": "present"},  # 09:35-09:48 (13 min present)
        {"start": 2880.0, "end": 3300.0, "state": "absent"},   # 09:48-09:55 (7 min early end)
    ]
    cs = evaluate_class_start(
        report_id="csr-comb",
        scheduled_start=s0,
        scheduled_end=e0,
        generated_at=e0,
        timeline=timeline,
    )
    ee = evaluate_early_end(
        report_id="eer-comb",
        scheduled_start=s0,
        scheduled_end=e0,
        generated_at=e0,
        timeline=timeline,
    )

    assert cs["status"] == "LATE_START"
    assert cs["actual_arrival_delay_s"] == 480.0
    assert cs["delay_beyond_grace_s"] == 180.0

    assert ee["status"] == "ENDED_EARLY_DID_NOT_RETURN"
    assert ee["durations"]["total_presence_s"] == 2100.0
    assert ee["durations"]["confirmed_absence_s"] == 1200.0
    assert ee["temporary_absence_seconds"] == 300.0
    assert ee["final_early_departure_s"] == 420.0
    assert ee["scheduled_duration_s"] == 3300.0
    assert round(ee["durations"]["total_presence_s"] / ee["scheduled_duration_s"], 4) == 0.6364


def test_safe_delete_children_prevents_escape_and_cleans_nested_files(tmp_path: Path) -> None:
    allowed = tmp_path / "private-data"
    target = allowed / "outputs" / "sess-1"
    outside = tmp_path / "outside"
    target.mkdir(parents=True)
    outside.mkdir(parents=True)
    secret = outside / "keep.txt"
    secret.write_text("protected")
    (target / "report.json").write_text("{}")
    link = target / "escape.txt"
    link.symlink_to(secret)

    removed, reclaimed, failed = _safe_delete_children(allowed / "outputs", allowed)
    assert removed >= 2
    assert reclaimed >= 2
    assert failed == []
    assert secret.is_file()  # target outside allowed_root untouched
    assert not (target / "report.json").exists()

    # Path outside allowed_root is refused cleanly
    r2, b2, f2 = _safe_delete_children(outside, allowed)
    assert (r2, b2, f2) == (0, 0, [])
    assert secret.is_file()


def test_clear_all_analysis_data_requires_exact_phrase() -> None:
    with pytest.raises(ValueError, match="CLEAR ALL ANALYSIS DATA"):
        clear_all_analysis_data("wrong phrase")

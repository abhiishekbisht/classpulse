"""Checks for durable report completion and immutable historical downloads."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from pypdf import PdfReader
import pytest
from reportlab.graphics.shapes import Rect
from sqlalchemy import select

from classpulse import server
from classpulse.analysis_report import generate_report, make_timeline_drawing
from classpulse.detectors import Frame, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.models import AnalysisOutput
from classpulse.pipeline_errors import PipelineFailure
from classpulse.presence import LivePresenceLedger, PresenceInterval
from classpulse.report_archive import build_inventory
from classpulse.report_completion import complete_analysis_report
from classpulse.repositories import StudioRepository
from classpulse.session import Phase, Session, StudioSessionPersistence
from tests.auth_test_helper import clear_auth_overrides, make_authenticated_client


def pending_live(duration: float) -> tuple[StudioRepository, str]:
    repo = StudioRepository()
    identifier = uuid4().hex
    repo.create_analysis(identifier, None, source_type="live_feed")
    repo.save_snapshot(dict(
        session_id=identifier, source_mode="live_feed", lifecycle="FINALIZING",
        duration=duration, elapsed=duration, expected_observation_count=0,
        analysis_complete=True, report_ready=False, report_status="generating",
        presence_ledger=LivePresenceLedger().snapshot(duration),
    ))
    return repo, identifier


def test_report_pdf_and_database_agree_for_a_legitimate_no_data_session(tmp_path):
    repo, sid = pending_live(7.)
    completed = complete_analysis_report(tmp_path, sid)
    out = tmp_path / "private-data/outputs" / sid
    report = json.loads((out / "report.json").read_text())
    assert completed["report_validation"]["monitoring_status"] == "no_data"
    assert sum(report["presence_totals"].values()) == 7.
    assert report["presence_totals"] == completed["totals"]
    assert report["detection_summary"]["coverage_ratio"] == 0.
    assert len((out / "observations.csv").read_text().splitlines()) == 1
    assert "No Data 7.0s" in " ".join(" ".join(
        page.extract_text() for page in PdfReader(out / "report.pdf").pages
    ).split())
    assert repo.analysis_snapshot(sid) == completed
    assert complete_analysis_report(tmp_path, sid, explicit_retry=True) == completed
    assert sum(item["type"] == "Final lecture summary" for item in completed["reports"]) == 1
    with repo.engine.connect() as conn:
        kinds = conn.scalars(select(AnalysisOutput.output_type).where(AnalysisOutput.analysis_session_id == sid))
        assert Counter(kinds) == {"report_json": 1, "observations_csv": 1, "report_pdf": 1}


def test_committed_analysis_rejects_an_unreadable_staged_pdf(tmp_path):
    repo, sid = pending_live(3.)
    out = tmp_path / "private-data/outputs" / sid

    def corrupt_pdf(root, identifier, channel=None, *, destination: Path):
        report = generate_report(root, identifier, channel, destination=destination)
        (destination / "report.pdf").write_bytes(b"Not a readable PDF")
        return report

    with patch("classpulse.analysis_report.generate_report", side_effect=corrupt_pdf):
        with pytest.raises(PipelineFailure):
            complete_analysis_report(tmp_path, sid)
    snapshot = repo.analysis_snapshot(sid)
    assert snapshot is not None
    assert snapshot["lifecycle"] == "FAILED"
    assert snapshot["report_ready"] is False
    assert not (out / "report.json").exists()
    assert complete_analysis_report(tmp_path, sid, explicit_retry=True)["report_ready"]


def test_observation_persistence_failure_keeps_analysis_failed_and_redacts_log(tmp_path, caplog):
    class UnavailableStore:
        attempts = 0

        def append_batch(self, session_id, rows):
            self.attempts += 1
            raise OSError("storage unavailable at rtsp://user:secret@private-camera/class")

        def count(self, session_id):
            return 0

    store = UnavailableStore()
    repo = StudioRepository()
    session = Session(tmp_path, 1., .2, Fusion(SyntheticDetector({})), scripted=True, defer_completion=True,
                      persistence=StudioSessionPersistence(), detection_store=store)
    repo.create_analysis(session.id, None)
    frames = [Frame(identifier=i, timestamp=i * .2, image=np.zeros((100, 120, 3), dtype=np.uint8))
              for i in range(5)]
    with pytest.raises(PipelineFailure, match="Observation persistence failed"):
        session.run(frames)
    assert store.attempts == 3
    assert session.phase == Phase.FAILED
    snapshot = repo.analysis_snapshot(session.id)
    assert snapshot is not None
    assert snapshot["failure_stage"] == "observation_persistence"
    assert snapshot["report_ready"] is False
    assert repo.observation_count(session.id) == 0
    assert session.id in caplog.text
    assert "secret" not in caplog.text and "private-camera" not in caplog.text


def test_pdf_timeline_renders_every_interval_with_proportional_width():
    timeline: list[PresenceInterval] = [
        PresenceInterval(start=float(i * 2), end=float(i * 2 + 2), state="present" if i % 2 else "unknown")
        for i in range(100)
    ]
    timeline.append(PresenceInterval(start=200., end=210., state="no_data"))
    drawing = make_timeline_drawing(timeline, 210., width=420., height=6.)
    assert len(drawing.contents) == 101
    later, final = drawing.contents[80], drawing.contents[-1]
    assert isinstance(later, Rect) and isinstance(final, Rect)
    assert later.x == 320.
    assert final.x == 400.
    assert final.width == 20.


def test_archived_partial_report_survives_restart_and_preserves_download(tmp_path, monkeypatch):
    sid = uuid4()
    filename = f"Archived_{sid.hex}.mp4"
    out = tmp_path / "private-data/outputs" / sid.hex
    out.mkdir(parents=True)
    original = json.dumps(dict(recording=dict(filename=filename, duration=120.),
                               detection_summary=dict(observed_role_seconds=96.))).encode()
    (out / "report.json").write_bytes(original)
    assert build_inventory(tmp_path)[str(sid)]["status"] == "incomplete"
    monkeypatch.setattr(server, "ROOT", tmp_path)
    client = make_authenticated_client(server.app)
    try:
        with client:
            assert client.post("/api/reports/recover").json()["recovered"] == 1
        with client:
            assert client.post("/api/reports/recover").json()["already_present"] == 1
            listing = client.get("/api/sessions", params=dict(search=filename, limit=1)).json()
            assert listing["total"] == 1
            entry = listing["sessions"][0]
            assert entry["id"] == str(sid)
            assert entry["report_ready"] is False and entry["report_available"] is True
            assert entry["present_seconds"] is None and entry["reanalysis_required"] is True
            response = client.get(f"/api/monitor/{sid}/report")
            assert response.json()["artifact_integrity"]["formats"] == ["json"]
            assert client.get(f"/api/monitor/{sid}/report.json").content == original
            assert client.get(f"/api/monitor/{sid}/report.pdf").status_code == 404
            assert client.post(f"/api/monitor/{sid}/report/retry").status_code == 409
        assert (out / "report.json").read_bytes() == original
    finally:
        clear_auth_overrides(server.app)

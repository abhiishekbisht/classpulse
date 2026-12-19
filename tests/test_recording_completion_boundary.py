from contextlib import nullcontext
from types import SimpleNamespace
from threading import Event

import cv2
import numpy as np
import pytest

from classpulse.monitor import Monitor
from classpulse.pipeline_errors import PipelineFailure


@pytest.mark.parametrize("frames,cancel,failed", [(50, False, False), (12, False, True), (12, True, False)])
def test_recorded_decoder_needs_validated_end(monkeypatch, frames, cancel, failed):
    session = SimpleNamespace(cancel=Event(), source_end=None, policy=SimpleNamespace(duration=5.), metadata={})

    class Capture:
        index = 0

        def isOpened(self):
            return True

        def read(self):
            if self.index == frames:
                if cancel:
                    session.cancel.set()
                return False, None
            self.index += 1
            return True, np.zeros((12, 12, 3), dtype=np.uint8)

        def get(self, field):
            return 10. if field == cv2.CAP_PROP_FPS else (self.index - 1) * 100.

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoCapture", lambda *args: Capture())
    source = SimpleNamespace(decoder_path="fixture", check_access=lambda: None)
    catalog = SimpleNamespace(analysis=lambda _: nullcontext(source))
    iterator = Monitor.recording(catalog, "fixture", session, 0., 10., 1)
    if failed:
        with pytest.raises(PipelineFailure, match="1.20s of 5.00s") as error:
            list(iterator)
        assert error.value.stage == "recording_decode"
        assert session.metadata["analysis_complete"] is False
    else:
        assert len(list(iterator)) == frames


def test_orphaned_recorded_worker_is_interrupted(monkeypatch):
    from classpulse import server

    snapshot = {"source_mode": "recorded_neural", "lifecycle": "RUNNING", "progress": .35}
    monkeypatch.setattr(server.StudioRepository, "analysis_snapshot", lambda *args: snapshot)
    monkeypatch.setattr(server, "_report_worker_active", lambda _: False)
    result = server.persisted_status("00000000-0000-0000-0000-000000000001")
    assert result["lifecycle"] == "INTERRUPTED"
    assert result["progress"] == .35
    assert snapshot["lifecycle"] == "RUNNING"


def test_playback_queries_source_clock():
    from uuid import uuid4
    from classpulse.detection_store import DetectionStore
    from classpulse.repositories import StudioRepository

    sid = str(uuid4())
    repo = StudioRepository()
    repo.create_analysis(sid, None, source_type="live_feed")
    repo.append_observations(sid, [{"seq": 1, "source_video_seconds": 2052.05,
                                    "elapsed": 12.05, "observation_state": "unknown"}])
    rows = DetectionStore().query_window(sid, start=2052., end=2052.1)
    assert len(rows) == 1 and rows[0]["elapsed"] == 12.05

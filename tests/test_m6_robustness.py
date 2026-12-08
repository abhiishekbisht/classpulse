"""M6 focused recorded-source and persistence-failure safety checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from threading import Event
from unittest.mock import patch

from tests.recording_fixtures import scheduled_fixture
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor, fixture
from classpulse.session import Phase, Session


class FakeCapture:
    def __init__(self, *, opened=True, frames=()):
        self.opened = opened
        self.frames = iter(frames)
        self.released = False

    def isOpened(self):
        return self.opened

    def get(self, key):
        return 10.0 if key == 5 else 0.0

    def read(self):
        return next(self.frames, (False, None))

    def release(self):
        self.released = True


class M6RobustnessTests(unittest.TestCase):
    def _source_session(self):
        return SimpleNamespace(cancel=Event(), period=.5, source_end=None,
                               policy=SimpleNamespace(duration=60))

    def test_unsupported_video_fails_actionably_and_releases_capture(self):
        capture = FakeCapture(opened=False)
        root = self.enterContext(TemporaryDirectory())
        catalog, ident, _ = scheduled_fixture(Path(root))
        fake_cv2 = SimpleNamespace(CAP_FFMPEG=1, VideoCapture=lambda *args: capture,
                                   CAP_PROP_FPS=5, CAP_PROP_POS_MSEC=0)
        with patch.dict("sys.modules", {"cv2": fake_cv2}), self.assertRaisesRegex(ValueError, "Cannot decode recording"):
            list(Monitor.recording(catalog, ident, self._source_session(), 0))
        self.assertTrue(capture.released)

    def test_empty_video_fails_actionably_and_releases_capture(self):
        capture = FakeCapture(frames=[])
        root = self.enterContext(TemporaryDirectory())
        catalog, ident, _ = scheduled_fixture(Path(root))
        fake_cv2 = SimpleNamespace(CAP_FFMPEG=1, VideoCapture=lambda *args: capture,
                                   CAP_PROP_FPS=5, CAP_PROP_POS_MSEC=0)
        with patch.dict("sys.modules", {"cv2": fake_cv2}), self.assertRaisesRegex(ValueError, "no decodable frames"):
            list(Monitor.recording(catalog, ident, self._source_session(), 0))
        self.assertTrue(capture.released)

    def test_sqlite_failure_leaves_failed_session_visible_not_absent(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "runtime"
            not_a_directory = root / "not-a-directory"
            not_a_directory.write_text("fixture")
            frames, fusion, _ = fixture()
            session = Session(runtime, 3300, 1, fusion)
            session.ledger = Ledger(not_a_directory / "reports.sqlite3")
            with self.assertRaises(FileExistsError):
                session.run(frames)
            self.assertEqual(session.phase, Phase.FAILED)
            stored = __import__("json").loads((runtime / "latest.json").read_text())
            self.assertEqual(stored["lifecycle"], "FAILED")
            self.assertIn("error", stored)
            self.assertNotEqual(stored.get("criterion"), "Not attended")


if __name__ == "__main__":
    unittest.main()

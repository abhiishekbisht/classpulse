"""Recording acceptance checks use only isolated, application-generated or inert bytes."""
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from classpulse import server
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor
from classpulse.recordings import RecordingCatalog, RecordingError


class RecordingPlaybackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.catalog = RecordingCatalog(self.root)
        for prop, value in {
            "ROOT": self.root,
            "monitor": Monitor(self.root),
            "ledger": Ledger(self.catalog.runtime / "reports.sqlite3"),
            "MIN_FREE_BYTES": 0,
        }.items():
            self.enterContext(patch.object(server, prop, value))
        self.client = self.enterContext(TestClient(server.app))

    def fixture(self):
        item = self.catalog.generate_blank()
        with self.catalog.connect() as db:
            path = db.execute("SELECT path FROM recordings WHERE id=?", (item["id"],)).fetchone()[0]
        return "/api/recordings/" + item["id"], Path(path)

    def upload(self, content, data=None):
        response = self.client.post("/api/recordings/upload",
                                    files={"file": ("blank.mp4", content, "video/mp4")}, data=data)
        self.assertEqual(response.status_code, 200)
        item = response.json()["recording"]
        return "/api/recordings/" + item["id"], item

    def review_fixture(self, item, **changes):
        # Exercise the technical evidence boundary using an inert test receipt in temp storage.
        # No actual institution, permission document, or real-world authorization is involved.
        folder = self.root / "private-data/recording-authorizations"
        evidence = folder / "evidence" / "unit-test-receipt"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_bytes(b"unit test input only")
        now = datetime.now(timezone.utc)
        grant = dict(recording_id=item["id"], recording_sha256=item["checksum"], permission_verified=True,
                     reviewed_by="test-reviewer", institution="test-fixture", purposes=["media_validation", "local_playback"],
                     valid_from=(now - timedelta(hours=1)).isoformat(), valid_until=(now + timedelta(hours=1)).isoformat(),
                     evidence_file=evidence.name, evidence_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest())
        grant.update(changes)
        manifest = folder / (item["id"] + ".json")
        manifest.write_text(json.dumps(grant))
        return manifest, evidence

    def test_generated_mp4_persisted_metadata_and_real_media(self):
        url, path = self.fixture()
        self.assertEqual(self.client.get(url).json()["source_category"], "application_generated_test")
        self.assertEqual(self.client.get(url + "/media").status_code, 409)
        validated = self.client.post(url + "/validate")
        self.assertEqual(validated.status_code, 200, validated.text)
        ident = validated.json()["id"]
        fresh = RecordingCatalog(self.root).get(ident)
        self.assertEqual(self.client.get(url).json(), fresh)
        self.assertEqual((fresh["width"], fresh["height"], fresh["frame_rate"], fresh["duration"]), (160, 96, 8, 2))
        for field in ("video_stream_available", "first_frame_decoded", "decoder_compatible", "can_play"):
            self.assertTrue(fresh[field], field)
        full = self.client.get(url + "/media")
        self.assertEqual(full.status_code, 200)
        self.assertEqual(full.headers["content-type"], "video/mp4")
        self.assertEqual(full.headers["accept-ranges"], "bytes")
        self.assertEqual(full.content, path.read_bytes())
        self.assertEqual(int(full.headers["content-length"]), len(full.content))
        self.assertEqual(hashlib.sha256(full.content).hexdigest(), fresh["checksum"])
        head = self.client.head(url + "/media")
        self.assertEqual((head.status_code, head.content, head.headers["content-length"]),
                         (200, b"", str(len(full.content))))

    def test_seeking_ranges_return_exact_bytes(self):
        url, path = self.fixture()
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        content = path.read_bytes()
        size = len(content)
        for value, start, end in [("0-0", 0, 0), ("16-95", 16, 95), ("100-", 100, size-1),
                                  ("-20", size-20, size-1), (f"3-{size+50}", 3, size-1)]:
            with self.subTest(value=value):
                response = self.client.get(url + "/media", headers={"Range": "bytes=" + value})
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response.headers["content-range"], f"bytes {start}-{end}/{size}")
                self.assertEqual(int(response.headers["content-length"]), end - start + 1)
                self.assertEqual(response.content, content[start:end+1])

    def test_large_range_streams_in_bounded_reads(self):
        _, path = self.fixture()
        # A legal MP4 free-space box lets a blank fixture span several streaming chunks.
        padding = bytes(150_000)
        data = path.read_bytes() + (len(padding) + 8).to_bytes(4, "big") + b"free" + padding
        url, item = self.upload(data)
        self.review_fixture(item)
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        with patch("classpulse.server.os.pread", wraps=os.pread) as reads:
            response = self.client.get(url + "/media", headers={"Range": "bytes=16-140000"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, data[16:140001])
        self.assertGreater(len(reads.call_args_list), 1)
        self.assertTrue(all(call.args[1] <= 64 * 1024 for call in reads.call_args_list))

    def test_invalid_ranges(self):
        url, path = self.fixture()
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        size = path.stat().st_size
        for value in ["bytes=-", "bytes=-0", "bytes=10-9", f"bytes={size}-", "bytes=bad", "bytes=1-2,4-5"]:
            with self.subTest(value=value):
                res = self.client.get(url + "/media", headers={"Range": value})
                self.assertEqual(res.status_code, 416)
                self.assertEqual(res.headers["content-range"], f"bytes */{size}")
        self.assertEqual(self.client.get("/api/recordings/no-such-id/media").status_code, 404)

    def test_uploaded_generated_bytes_cannot_inherit_provenance(self):
        url, path = self.fixture()
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        other, item = self.upload(path.read_bytes(), {"source_category": "application_generated_test", "approved": "true"})
        self.assertNotEqual(other, url)
        self.assertEqual(item["source_category"], "institutional_pending")
        with self.assertRaises(ValueError):
            self.catalog.add(path, "application_generated_test")
        with patch("classpulse.recordings.inspect_video", side_effect=AssertionError("unauthorized decode")):
            self.assertEqual(self.client.post(other + "/validate").status_code, 403)
            self.assertEqual(self.client.get(other + "/media", headers={"Range": "bytes=0-3"}).status_code, 403)

    def test_discovery_blocks_open_and_decode_without_evidence(self):
        base = self.catalog.roots[0]
        base.mkdir()
        (base / "unreviewed.mp4").write_bytes(b"inert")
        self.catalog.scan()
        item, = self.catalog.list()
        url = "/api/recordings/" + item["id"]
        with patch.object(RecordingCatalog, "_open", side_effect=AssertionError("opened unreviewed media")):
            self.assertEqual(self.client.post(url + "/validate").status_code, 403)
            self.assertEqual(self.client.get(url + "/media").status_code, 403)
            self.assertFalse(self.client.get(url).json()["can_play"])

    def test_purposes_evidence_revocation_and_expiry(self):
        _, path = self.fixture()
        url, item = self.upload(path.read_bytes())
        self.review_fixture(item, purposes=["media_validation"])
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        self.assertEqual(self.client.get(url + "/media").status_code, 403)
        manifest, evidence = self.review_fixture(item, purposes=["local_playback"])
        self.assertEqual(self.client.post(url + "/validate").status_code, 403)
        self.assertEqual(self.client.get(url + "/media").content, path.read_bytes())
        self.assertEqual(self.client.get(url).json()["source_category"], "institutional_authorized")
        evidence.write_bytes(b"modified")
        self.assertEqual(self.client.get(url + "/media").status_code, 403)
        self.review_fixture(item, valid_until=datetime.now(timezone.utc).isoformat())
        self.assertEqual(self.client.get(url + "/media").status_code, 403)
        manifest.unlink()
        self.assertEqual(self.client.get(url + "/media").status_code, 403)

    def test_invalid_evidence_and_identity_are_denied(self):
        url, item = self.upload(b"inert data")
        for changes in [dict(permission_verified=False), dict(recording_id="other"), dict(recording_sha256="0"*64),
                        dict(valid_from="2020-01-01"), dict(purposes=["inference"]), dict(reviewed_by=""),
                        dict(evidence_file="../receipt"), dict(evidence_sha256="wrong")]:
            with self.subTest(changes=changes):
                self.review_fixture(item, **changes)
                self.assertEqual(self.client.post(url + "/validate").status_code, 403)
        manifest, evidence = self.review_fixture(item)
        evidence.unlink()
        self.assertEqual(self.client.post(url + "/validate").status_code, 403)
        evidence.symlink_to(manifest)
        self.assertEqual(self.client.post(url + "/validate").status_code, 403)

    def test_corrupt_and_empty_validation_results_persist(self):
        base = self.catalog.roots[0]
        base.mkdir()
        for name, data in [("empty", b""), ("broken", b"\x00\x00\x00\x18ftypisom" + bytes(32))]:
            with self.subTest(name=name):
                path = base / (name + ".mp4")
                path.write_bytes(data)
                item, _ = self.catalog.add(path, "discovered")
                self.review_fixture(item, recording_sha256=hashlib.sha256(data).hexdigest())
                url = "/api/recordings/" + item["id"]
                res = self.client.post(url + "/validate")
                self.assertEqual(res.status_code, 422)
                result = self.client.get(url).json()
                self.assertEqual(result["processing_status"], "invalid")
                self.assertEqual(result["validation"], res.json()["detail"])
                self.assertFalse(result["first_frame_decoded"])
                self.assertFalse(result["decoder_compatible"])
                self.assertEqual(self.client.get(url + "/media").status_code, 409)

    def test_changed_bytes_and_symlink_substitution_invalidate_playback(self):
        url, path = self.fixture()
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        before = path.stat()
        data = path.read_bytes()
        path.write_bytes(bytes(len(data)))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(self.client.get(url + "/media").status_code, 409)
        with patch("classpulse.recordings.inspect_video", side_effect=AssertionError("decoded replacement")):
            self.assertEqual(self.client.post(url + "/validate").status_code, 403)
        target = self.root / "unapproved.mp4"
        target.write_bytes(data)
        path.unlink()
        path.symlink_to(target)
        self.assertEqual(self.client.get(url + "/media").status_code, 409)
        self.assertEqual(self.client.post(url + "/validate").status_code, 409)
        self.assertFalse(self.client.get(url).json()["can_play"])

    def test_parent_symlink_is_rejected(self):
        url, path = self.fixture()
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        moved = self.root / "moved"
        path.parent.rename(moved)
        path.parent.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.client.get(url + "/media").status_code, 409)

    def occurrence(self, source, **changes):
        return dict(dict(lecture_id="A-1", room="Fixture room", teacher="Fixture assignment",
                         date="2026-12-08", timezone="Asia/Kolkata", period="1",
                         source=source, start="09:00", end="09:30", capture_offset_seconds=0),
                    **changes)

    def launch(self, ident):
        return self.client.post("/api/monitor", json={"recording_id": ident, "occurrence_id": "A-1"})

    def test_normal_occurrences_use_own_duration_and_no_immediate_exception(self):
        for ident, end, seconds in [("half-hour", "09:30", 1800), ("three-quarters", "09:45", 2700)]:
            row = self.occurrence("On time", lecture_id=ident, end=end, monitoring_mode="synthetic_demo")
            self.assertEqual(self.client.put("/api/timetable", json=[row]).status_code, 200)
            res = self.client.post("/api/monitor", json=dict(source="On time", occurrence_id=ident, duration=55))
            self.assertEqual(res.status_code, 202)
            server.monitor.worker.join(8)
            snap = self.client.get("/api/monitor").json()
            self.assertEqual((snap["duration"], snap["start_status"]), (seconds, "Started on time"))
            self.assertEqual(sum(snap["totals"].values()), seconds)
            reports = self.client.get(f"/api/monitor/{snap['session_id']}/reports").json()["reports"]
            self.assertEqual([r["report"]["type"] for r in reports], ["Final lecture summary"])
            self.assertEqual(reports[0]["report"]["duration"], seconds)

    def test_dated_occurrence_is_immutable_across_removal_and_reschedule(self):
        row = self.occurrence("a" * 32)
        put = lambda rows: self.client.put("/api/timetable", json=rows)
        self.assertEqual(put([row]).status_code, 200)
        self.assertEqual(put([]).status_code, 200)
        self.assertEqual(put([dict(row, end="09:31")]).status_code, 422)
        self.assertFalse(self.client.get("/api/timetable").json()["entries"])
        next_day = dict(row, lecture_id="other", date="2026-12-09")
        self.assertEqual(put([row, next_day]).status_code, 200)
        self.assertEqual(put([row, dict(next_day, date=row["date"])]).status_code, 422)
        self.assertEqual(put([dict(next_day, timezone="Not/AZone")]).status_code, 422)

    def test_recorded_start_requires_stable_assignment_and_explicit_clock(self):
        url, _ = self.fixture()
        ident = self.client.post(url + "/validate").json()["id"]
        self.assertEqual(self.client.post("/api/monitor", json={"recording_id":ident}).status_code, 422)
        row = self.occurrence(ident)
        no_clock = dict(row)
        del no_clock["capture_offset_seconds"]
        self.assertEqual(self.client.put("/api/timetable", json=[no_clock]).status_code, 422)
        self.assertEqual(self.client.put("/api/timetable", json=[dict(row, capture_offset_seconds=-4)]).status_code, 200)
        self.assertEqual(self.launch(ident).status_code, 422)
        self.assertEqual(self.client.post("/api/monitor", json={"recording_id":ident,"timetable_slot":0}).status_code, 422)

    def test_lecture_purpose_and_reviewer_source_kind_are_independent_of_playback(self):
        _, path = self.fixture()
        url, item = self.upload(path.read_bytes(), {"approved": "true", "recording_kind": "lecture"})
        ident = item["id"]
        self.assertEqual(self.client.put("/api/timetable", json=[self.occurrence(ident)]).status_code, 200)
        self.assertEqual(self.launch(ident).status_code, 403)
        self.review_fixture(item)
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        self.assertEqual(self.client.get(url + "/media").status_code, 200)
        self.assertEqual(self.launch(ident).status_code, 403)
        purposes = ["media_validation", "local_playback", "lecture_analysis"]
        for kind in ("exam", "unknown", "generated_fixture"):
            self.review_fixture(item, purposes=purposes, recording_kind=kind)
            self.assertFalse(self.client.get(url).json()["can_analyze"])
            self.assertEqual(self.launch(ident).status_code, 403)
        manifest, _ = self.review_fixture(item, purposes=purposes, recording_kind="lecture")
        with self.catalog.analysis(ident) as pinned:
            pinned.check_access()
            manifest.unlink()
            with self.assertRaisesRegex(RecordingError, "revoked"):
                pinned.check_access()
        self.assertEqual(self.launch(ident).status_code, 403)
        self.review_fixture(item, purposes=purposes, recording_kind="lecture",
                            valid_until=datetime.now(timezone.utc).isoformat())
        self.assertEqual(self.launch(ident).status_code, 403)

    def test_changed_and_unvalidated_recording_cannot_launch(self):
        url, path = self.fixture()
        ident = self.client.get(url).json()["id"]
        self.assertEqual(self.client.put("/api/timetable", json=[self.occurrence(ident)]).status_code, 200)
        self.assertEqual(self.launch(ident).status_code, 409)
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        with self.catalog.analysis(ident) as pinned:
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(RecordingError, "changed"):
                pinned.check_access()
        self.assertEqual(self.launch(ident).status_code, 409)

    def test_cli_refuses_an_unreviewed_id_and_legacy_path_before_decoding(self):
        from classpulse import infer
        from contextlib import redirect_stderr
        from io import StringIO
        import sys
        _, item = self.upload(b"inert")
        for args in (["--recording-id",item["id"],"--occurrence-id","A-1"],
                     ["--video","private.mp4","--approved"]):
            with (patch.object(infer, "ROOT", self.root), patch.object(sys, "argv", ["infer", *args]),
                  patch.object(infer, "_run", side_effect=AssertionError("unauthorized inference")),
                  redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
                infer.main()

    def test_revocation_during_worker_session_fails_without_completed_summary(self):
        from classpulse.detectors import SyntheticDetector
        from classpulse.fusion import Fusion
        from classpulse.session import Session
        _, path = self.fixture()
        url, item = self.upload(path.read_bytes())
        manifest, _ = self.review_fixture(item, recording_kind="lecture",
                                          purposes=["media_validation", "lecture_analysis"])
        self.assertEqual(self.client.post(url + "/validate").status_code, 200)
        self.assertEqual(self.client.get(url + "/media").status_code, 403)
        session = Session(self.root / "worker", 1800, .5, Fusion(SyntheticDetector({})))
        frames = Monitor.recording(self.catalog, item["id"], session, 15)

        def revoke_after_first_sample():
            yield next(frames)
            manifest.unlink()
            yield from frames
        with self.assertRaisesRegex(RecordingError, "revoked"):
            session.run(revoke_after_first_sample())
        self.assertEqual(session.snapshot["lifecycle"], "FAILED")
        self.assertFalse(session.ledger.current(session.id))

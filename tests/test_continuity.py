import asyncio
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from classpulse import server
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.monitor import fixture
from classpulse.session import Session
from classpulse.tracking import Detection, TrackManager


def box(x, width=40):
    return x-width/2, 10, x+width/2, 50


class ContinuityTests(unittest.TestCase):
    def replay(self, centers, backend=None, people=None, extra=None, skip=(), runtime=None):
        if runtime is None:
            tmp = TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            runtime = Path(tmp.name)
        teachers, persons = {}, {}
        for t, x in enumerate(centers):
            def prediction(center, label, key):
                return Prediction(t, t, box(center), 'fixture', '1', label, .94, 'script', key)
            if x is not None:
                teachers[t] = [prediction(x, 'teacher', backend(t) if backend else 'A')]
            if extra and t in extra:
                teachers.setdefault(t, []).append(prediction(extra[t], 'teacher', 'rival'))
            if people and t in people:
                persons[t] = [prediction(p, 'person', None) for p in people[t]]
        fusion = Fusion(SyntheticDetector(teachers), SyntheticDetector(persons), cadence=1)
        _, _, geometry = fixture()
        session = Session(runtime, 3300, 1, fusion, geometry=geometry, scripted=True)
        frame = SimpleNamespace(shape=(100, 100, 3))
        session.run(Frame(t, t, frame) for t in range(len(centers)) if t not in skip)
        return session

    @staticmethod
    def state(session, t):
        return next(i['state'] for i in session.snapshot['intervals'] if i['start'] <= t < i['end'])

    @staticmethod
    def departure(session):
        return next(r for r in session.ledger.current(session.id) if r['report']['type'] == 'Early End Report')

    def test_motion_supported_fragment_revises_departure_after_fresh_entry(self):
        centers = [44, 44, 44, 55, 58, 62, None, 70, 74, 67, 55, 44, 44]
        s = self.replay(centers, lambda t: 'A' if t < 6 else 'B')
        row = self.departure(s)
        self.assertEqual([r['report']['return_at'] for r in s.ledger.history(row['report_id'])], [None, 11])
        self.assertEqual(row['report']['return_attribution']['method'], 'motion_supported_fragment')
        entry = next(e for e in s.ledger.events(s.id) if e['event_type'] == 'entry')
        self.assertNotEqual(entry['provenance']['parent_track_id'], entry['provenance']['track_id'])
        self.assertIsNotNone(entry['provenance']['parent_track_id'])
        self.assertEqual((entry['source_timestamp'], entry['confirmation_timestamp']), (11, 12))
        self.assertEqual([self.state(s, t) for t in (6, 7, 8)], ['unknown']*3)

    def test_nearby_static_replacement_and_interrupted_camera_cannot_close_exit(self):
        centers = [44, 44, 44, 55, 58, 62, None, 62, 60, 55, 44, 44]
        for skip, x in [((), 62), ((6,), 70)]:
            centers[7] = x
            with self.subTest(skip=skip):
                s = self.replay(centers, lambda t: 'A' if t < 6 else 'B', skip=skip)
                self.assertTrue(any(e['event_type'] == 'entry' for e in s.ledger.events(s.id)))
                self.assertIsNone(self.departure(s)['report']['return_at'])
                self.assertEqual(self.state(s, 6), 'no_data' if skip else 'unknown')

    def test_same_backend_cannot_bypass_velocity_or_shape_discontinuity(self):
        for timestamp, candidate in [(.021, box(60)), (.03, box(46, 64)), (1, box(130))]:
            with self.subTest(candidate=candidate):
                manager = TrackManager()
                for t in (0, .01, .02):
                    prior, = manager.update([Detection(t, box(44), .95, 'stable')])
                new, = manager.update([Detection(timestamp, candidate, .95, 'stable')])
                self.assertNotEqual(new.track_id, prior.track_id)
                self.assertNotIn(prior.track_id, manager.tracks)
                self.assertIsNone(new.parent_id)
                self.assertEqual(len(new.observations), 1)

    def test_crossing_student_breaks_role_even_when_backend_id_survives(self):
        s = self.replay([30, 32, 34, 42, 50, 54, 56, 58, 60],
                        people={0:[30, 90], 1:[32, 80], 2:[34, 70], 3:[42, 49], 4:[50, 44]})
        self.assertEqual([self.state(s, t) for t in (2, 3, 4, 5, 6, 7, 8)],
                         ['present', 'unknown', 'unknown', 'unknown', 'unknown', 'unknown', 'present'])
        self.assertFalse(any(e['event_type']=='exit' for e in s.ledger.events(s.id)))

    def test_overlapping_suppressed_candidate_cannot_contribute_role_history(self):
        s = self.replay([40]*7, extra={0:44, 1:43, 2:42})
        self.assertEqual((s.snapshot['first_teacher_observation'], s.snapshot['role_confirmed_at']), (3, 5))

    def test_two_plausible_predecessors_cannot_create_lineage(self):
        tracks = TrackManager()
        for t in range(3):
            tracks.update([Detection(t, box(30+t), .9, 1), Detection(t, box(54-t), .9, 2)])
        merged, = tracks.update([Detection(3, box(42), .9, 1)])
        self.assertTrue(merged.ambiguous)
        self.assertIsNone(merged.parent_id)
        self.assertEqual(len(tracks.tracks), 1)

    def test_person_only_bridge_does_not_backdate_new_role_to_stale_sighting(self):
        centers = [44]+[None]*10+[44]*3
        s = self.replay(centers, people={t:[44] for t in range(len(centers))})
        self.assertEqual((s.snapshot['first_teacher_observation'], s.snapshot['role_confirmed_at']), (11, 13))
        self.assertEqual(self.state(s, 10), 'unknown')

    def test_worker_lease_excludes_second_process_and_recovers_after_owner_exit(self):
        with TemporaryDirectory() as tmp, patch.object(server, 'ROOT', Path(tmp)):
            script = """import asyncio, os, sys
from pathlib import Path
from classpulse import server
server.ROOT = Path(sys.argv[1])
async def main():
    async with server.single_worker(server.app):
        os._exit(0)
asyncio.run(main())
"""
            def attempt():
                return subprocess.run([sys.executable, '-c', script, tmp], capture_output=True, text=True, timeout=10)
            async def while_owned():
                async with server.single_worker(server.app):
                    rejected = attempt()
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn('Another dashboard worker', rejected.stderr)
            asyncio.run(while_owned())
            self.assertEqual(attempt().returncode, 0)
            self.assertEqual(attempt().returncode, 0)

    def test_cached_prediction_for_a_previous_frame_cannot_verify_a_role(self):
        prior = Prediction(1, 1, box(44), 'mock', '1', 'teacher', .99, 'fixture')
        detector = SimpleNamespace(predict=lambda frame: [prior])
        self.assertEqual(Fusion(detector).predict(Frame(2, 2, None)), [])

    def test_new_fragment_reversing_the_predicted_motion_cannot_revise_departure(self):
        centers = [44, 44, 44, 55, 58, 62, None, 70, 63, 55, 44, 44]
        s = self.replay(centers, lambda t: 'A' if t < 6 else 'B')
        self.assertTrue(any(e['event_type'] == 'entry' for e in s.ledger.events(s.id)))
        self.assertIsNone(self.departure(s)['report']['return_at'])

    def test_provisional_backend_change_discards_first_role_vote_and_doorway_anchor(self):
        s = self.replay([56, 44, 44, 44], lambda t: 'old' if t == 0 else 'new')
        self.assertEqual((s.snapshot['first_teacher_observation'], s.snapshot['role_confirmed_at']), (1, 3))
        self.assertIsNone(s.snapshot['doorway_entry'])

    def test_duplicate_backend_id_is_ambiguous_for_both_detections(self):
        tracks = TrackManager()
        rows = [Detection(0, box(x), .95, 'duplicated') for x in (20, 90)]
        self.assertTrue(all(track.ambiguous for track in tracks.update(rows)))

    def test_sessions_reusing_track_ids_have_separate_persisted_lineage(self):
        from classpulse.ledger import Ledger

        centers = [44, 44, 44, 55, 58, 62, None, 70, 74, 67, 55, 44, 44]
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        first, second = [self.replay(centers, lambda t: 'A' if t < 6 else 'B', runtime=Path(tmp.name))
                         for _ in range(2)]
        def entry(session):
            reopened = Ledger(session.ledger.path)
            return next(e for e in reopened.events(session.id) if e['event_type'] == 'entry')
        a, b = entry(first), entry(second)
        self.assertEqual(a['provenance']['track_id'], b['provenance']['track_id'])
        self.assertNotEqual(a['session_id'], b['session_id'])
        self.assertEqual({e['provenance']['session_id'] for e in first.ledger.events(second.id)}, {second.id})
        self.assertEqual({r['lecture_id'] for r in second.ledger.current(first.id)}, {first.id})

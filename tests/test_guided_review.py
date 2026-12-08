import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from fastapi.testclient import TestClient

from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.monitor import DEMO, fixture
from classpulse.server import app
from classpulse.session import Session


class GuidedReviewTests(unittest.TestCase):
    def test_another_tracks_entry_cannot_close_departure(self):
        _, _, geometry = fixture()
        # The first teacher exits. After a camera gap, a fresh track enters.
        times = [0, 1, 2, 3, 4, 5, 6, 20, 21, 22]
        centers = [56, 44, 44, 44, 56, 56, 56, 56, 44, 44]
        rows = {t: [Prediction(t, t, (x-20, 10, x+20, 50), 'mock', '1', 'teacher', .92, 'script')]
                for t, x in zip(times, centers)}
        with TemporaryDirectory() as root:
            session = Session(Path(root), 3300, 1, Fusion(SyntheticDetector(rows)), geometry=geometry)
            image = SimpleNamespace(shape=(100, 100, 3))
            snapshot = session.run(Frame(t, t, image) for t in times)
            events = session.ledger.events(session.id)
            self.assertIn(('entry', 21), [(e['event_type'], e['source_timestamp']) for e in events])
            early, = [r for r in snapshot['reports'] if r['type'] == 'Early End Report']
            self.assertIsNone(early['return_at'])

    def test_guide_checkpoints_keep_revisions_in_order(self):
        client = TestClient(app)
        self.assertEqual(client.get('/guide').status_code, 200)
        self.assertEqual(client.get('/api/guide', params={'scenario': 'actual.mp4'}).status_code, 404)
        first = client.get('/api/guide', params={'scenario': DEMO}).json()
        key, = [key for key in first['histories'] if 'Early End Report' in key]
        self.assertEqual([r['report']['return_at'] for r in first['histories'][key]], [None, 9])
        self.assertTrue(any(p['revisions'].get(key) == 1 for p in first['checkpoints']))
        last = first['checkpoints'][-1]['snapshot']
        self.assertTrue(last['scripted'])
        self.assertEqual(last['totals']['no_data'], 3285)
        second = client.get('/api/guide', params={'scenario': 'Absent first fifteen minutes'}).json()
        final = second['checkpoints'][-1]['snapshot']
        self.assertNotEqual(last['session_id'], final['session_id'])
        reports = {r['type']: r for r in final['reports']}
        self.assertEqual(reports['Preliminary Report']['generated_at'], 600)
        self.assertEqual(reports['Class Start Report']['generated_at'], 900)
        self.assertIn('Final lecture summary', reports)

    def test_dashboard_reports_remain_pinned_after_worker_replacement(self):
        from unittest.mock import patch
        from classpulse.ledger import Ledger

        with TemporaryDirectory() as directory:
            db = Ledger(Path(directory) / 'reports.sqlite3')
            for session in ('previous', 'current'):
                db.sync(session, [dict(type='Final lecture summary', event_at=3300, status=session)])
            with patch('classpulse.server.ledger', db):
                rows = TestClient(app).get('/api/monitor/previous/reports').json()['reports']
                self.assertEqual([row['lecture_id'] for row in rows], ['previous'])

    def test_disputed_doorway_crossing_is_not_replayed_when_rival_disappears(self):
        _, _, geometry = fixture()
        rows = {}
        for t in range(7):
            # Two nonoverlapping silhouettes cross simultaneously on different image rows.
            center = 56 if t == 0 else 44
            rows[t] = [Prediction(t, t, (center-20, y, center+20, y+10),
                                  'mock', '1', 'teacher', .92, 'script')
                       for y in ([20, 60] if t <= 2 else [20])]
        image = SimpleNamespace(shape=(100, 100, 3))
        with TemporaryDirectory() as root:
            session = Session(Path(root), 3300, 1, Fusion(SyntheticDetector(rows)), geometry=geometry)
            result = session.run(Frame(t, t, image) for t in rows)
            self.assertIsNone(result['doorway_entry'])
            self.assertEqual(result['first_teacher_observation'], 3)
            self.assertEqual(result['role_confirmed_at'], 5)

    def test_off_grid_deadlines_record_actual_publication_time(self):
        image = SimpleNamespace(shape=(100, 100, 3), reviewed_empty=True)
        with TemporaryDirectory() as root:
            session = Session(Path(root), 1000, 7, Fusion(SyntheticDetector({})),
                              scripted=True, preliminary=True)
            result = session.run(Frame(i, t, image) for i, t in enumerate(range(0, 1000, 7)))
        reports = {r['type']: r for r in result['reports']}
        for name, deadline, published in [('Preliminary Report', 600, 602),
                                           ('Class Start Report', 900, 903)]:
            self.assertEqual((reports[name]['event_at'], reports[name]['generated_at']),
                             (deadline, published))

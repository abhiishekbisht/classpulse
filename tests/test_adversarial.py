"""Regression cases using synthetic observations and isolated storage."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from classpulse.calibration import DirectionalLine
from classpulse.intelligence import CandidateEvidence, TeacherIntelligence
from classpulse.ledger import Ledger
from classpulse.policy import Lecture, Policy, State
from classpulse.tracking import Detection, TrackManager


class AdversarialTests(unittest.TestCase):
    def test_recycled_backend_id(self):
        manager = TrackManager()
        first = manager.update([Detection(0,(0,0,1,1),.9,7)])[0]
        other = manager.update([Detection(1,(20,20,21,21),.9,7)])[0]
        self.assertNotEqual(first.track_id, other.track_id)

    def test_incumbent_tie_is_unknown(self):
        resolver = TeacherIntelligence(minimum_samples=1, ambiguity_margin=.04)
        one = lambda key,t: CandidateEvidence(key,t,.95)
        self.assertEqual(resolver.update(0,[one('A',0)]).track_id,'A')
        self.assertIsNone(resolver.update(1,[one('A',1),one('B',1)]).track_id)

    def test_observation_at_inclusive_deadline_blocks_absence(self):
        lecture = Lecture()
        lecture.add(0,900,State.ABSENT)
        lecture.add(900,903,State.PRESENT)
        self.assertEqual(lecture.snapshot(900)['start_status'],'Needs review / no data')

    def test_zero_duration(self):
        with self.assertRaises(ValueError):
            Policy(duration=0,grace=0,end_grace=0,attendance_deadline=0)

    def test_invalid_line(self):
        with self.assertRaises(ValueError):
            DirectionalLine((0,),(.5,.5))

    def test_stale_snapshot_cannot_reverse_review(self):
        from classpulse import server
        with TemporaryDirectory() as tmp, patch.object(server,'ledger',Ledger(Path(tmp)/'db')):
            old = dict(type='Class Start Report',status='Late start',event_at=400)
            current = dict(old,status='Started on time',event_at=50)
            record, = server.ledger.sync('real',[current])
            server.ledger.amend(record['report_id'],review_status='confirmed')
            with patch.object(server,'session',return_value=dict(session_id='real',reports=[old])):
                item, = server.reports('actual')['reports']
            self.assertEqual(item['report'],current)
            self.assertEqual(item['review_status'],'confirmed')

    def test_exit_disappearance_and_reacquisition(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from classpulse import infer
        from classpulse.detectors import SyntheticDetector, Prediction
        # Wide boxes overlap while the foot crosses; frame 5 is occluded.
        centers = [44,44,44,56,56,None,None,44,44,44]
        frames = {}
        for t,x in enumerate(centers):
            if x is not None:
                frames[t] = [Prediction(t,t,(x-20,10,x+20,50),'model','1','teacher',.9,'mock')]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            from tests.recording_fixtures import scheduled_fixture
            _, ident, occurrence = scheduled_fixture(root, '09:17')
            video, weights = root/'fake.mp4', root/'fake.pt'
            video.touch()
            weights.touch()
            zone = [[0,0],[1,0],[1,1],[0,1]]
            calibration = root/'room.json'
            calibration.write_text(json.dumps(dict(teaching_zone=zone,seating_zone=zone,
                        entrance_exit_line=dict(start=[.5,.2],end=[.5,.8]))))
            capture = Mock()
            capture.get.side_effect = [1]+[1000*t for t in range(len(centers))]
            capture.read.side_effect = [(True,SimpleNamespace(shape=(100,100,3)))]*len(centers)+[(False,None)]
            cv = SimpleNamespace(VideoCapture=lambda *_:capture,CAP_FFMPEG=1,CAP_PROP_FPS=1,CAP_PROP_POS_MSEC=2)
            with patch.object(infer,'ROOT',root),patch.object(infer,'LocalDetector',return_value=SyntheticDetector(frames)),patch.dict('sys.modules',cv2=cv),patch('sys.argv',['infer','--approved','--recording-id',ident,'--occurrence-id',occurrence['lecture_id'],'--weights',str(weights),'--calibration',str(calibration)]):
                infer.main()
            data=json.loads((root/'private-data/runtime/latest.json').read_text())
            def state(t):
                return next(i['state'] for i in data['intervals'] if i['start']<=t<i['end'])
            self.assertEqual([state(t) for t in (3,4,5,7,10)],['unknown','absent','unknown','present','no_data'])
            self.assertEqual(sum(data['totals'].values()),1020)
            early, = [r for r in data['reports'] if r['type']=='Early End Report']
            self.assertEqual((early['event_at'],early['generated_at'],early['return_at']),(3,4,None))

    def test_retroactive_start_is_one_current_report(self):
        from classpulse.reporting import ReportService
        lecture = Lecture()
        service = ReportService('test')
        lecture.confirm_arrival(400,401)
        service.refresh(lecture,401)
        lecture.confirm_arrival(299,500)
        current, = service.refresh(lecture,500)
        self.assertEqual(current.report['minutes_late'],0)
        self.assertEqual(current.report['status'],'Withdrawn')
        self.assertEqual(current.report['previous_status'],'Late start')

    def test_long_stable_interval(self):
        lecture = Lecture()
        for t in range(1000):
            lecture.add(t,t+1,State.UNKNOWN)
        self.assertEqual(len(lecture.intervals),1)
        self.assertEqual(lecture.snapshot(1000)['totals']['unknown'],1000)

    def test_different_images_same_recording_leak(self):
        from ml.audit_dataset import audit
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'data.yaml').write_text('names: [teacher]')
            groups = {}
            for split in ('val','train'):
                image = root/'images'/split/'frame.jpg'
                image.parent.mkdir(parents=True)
                image.write_bytes(split.encode())
                label = root/'labels'/split/'frame.txt'
                label.parent.mkdir(parents=True)
                label.touch()
                groups[image.relative_to(root).as_posix()] = 'lecture-17'
            self.assertTrue(any('Recording spans splits' in issue for issue in audit(root,groups)['issues']))

    def test_corrupt_clock_does_not_poison_next_frame(self):
        from classpulse.timebase import TimestampKind, TimestampNormalizer, SourceTimestamp
        clock = TimestampNormalizer()
        with self.assertRaises(ValueError):
            clock.normalize(SourceTimestamp(float('nan'),TimestampKind.RELATIVE_SECONDS))
        self.assertEqual(clock.normalize(SourceTimestamp(3,TimestampKind.RELATIVE_SECONDS)).source_seconds,0)

    def test_registered_artifact_changed(self):
        from classpulse.detectors import Frame, ModelSpec, LocalDetector, ModelError
        from unittest.mock import Mock
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'example.pt'
            path.write_bytes(b'synthetic bytes')
            spec = ModelSpec.from_config(dict(identifier='test',version='one',backend='ultralytics',
                         checkpoint=path.name,label='teacher',sha256='0'*64),path.parent)
            loader = Mock()
            with self.assertRaisesRegex(ModelError,'checksum'):
                LocalDetector(spec,.6,'cpu',loader).predict(Frame(0,0,None))
            loader.assert_not_called()

    def test_frame_confidence_unavailable_and_bad_geometry(self):
        from fastapi.testclient import TestClient
        from classpulse.server import app
        c = TestClient(app)
        self.assertIsNone(c.get('/api/demo').json()['frame']['confidence'])
        cfg = c.get('/api/calibration').json()
        cfg['teaching_zone'] = [[0,0],[.5,.5],[1,1]]
        self.assertEqual(c.put('/api/calibration',json=cfg).status_code,422)
        self.assertEqual(c.post('/api/reports/example/evidence',json={}).status_code,422)

    def test_equal_overlap_does_not_inherit_either_history(self):
        tracks = TrackManager()
        previous = tracks.update([Detection(0,(0,0,10,10),.8),Detection(0,(4,0,14,10),.9)])
        merged, = tracks.update([Detection(1,(2,0,12,10),.95)])
        self.assertNotIn(merged.track_id,{t.track_id for t in previous})

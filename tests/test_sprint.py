from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from classpulse.calibration import DirectionalLine, DoorwayObserver
from classpulse.detectors import Frame, Prediction, ModelSpec, LocalDetector, ModelError, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.intelligence import CandidateEvidence, TeacherIntelligence
from classpulse.ledger import Ledger


class SprintTests(unittest.TestCase):
    def test_doorway(self):
        line = DirectionalLine((.5,.2), (.5,.8))
        self.assertIsNone(line.crossing((.4,.9), (.6,.9)))
        observer = DoorwayObserver(line)
        events = [observer.update(t, (x,.5)) for t,x in enumerate([.7,.499,.3,.3,.7,.7])]
        self.assertEqual(events, [None,None,None,("entry",2),None,("exit",4)])
        self.assertIsNone(observer.update(20,(.3,.5)))

    def test_model_guards(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"fake.pt"
            loader = Mock()
            det = LocalDetector(ModelSpec("E02","1","ultralytics",path,"teacher"),.6,"cpu",loader)
            with self.assertRaises(ModelError):
                det.predict(Frame(0,0,None))
            loader.assert_not_called()
            path.touch()
            loader.return_value.names = {0:"person"}
            with self.assertRaises(ModelError):
                det.predict(Frame(0,0,None))

    def test_fusion(self):
        def row(label, score):
            return Prediction(1,1,(0,0,4,4),label,"1",label,score,"fixture")
        primary = SyntheticDetector({1:[row("teacher",.8),row("teacher",.7)]})
        secondary = SyntheticDetector({1:[row("person",.95)]})
        fused = Fusion(primary, secondary)
        frame = Frame(1,1,None)
        candidate, = fused.predict(frame)
        self.assertEqual((candidate.agreement,candidate.teacher.confidence),("matched",.8))
        self.assertEqual(fused.predict(frame)[0].agreement,"unchecked")

    def test_occlusion(self):
        engine = TeacherIntelligence()
        decisions = [engine.update(t,[CandidateEvidence("A",t,.95,role_hint=1)]) for t in range(3)]
        self.assertEqual([d.track_id for d in decisions],[None,None,"A"])
        self.assertIsNone(engine.update(3,[]).track_id)
        engine.reset_role()
        self.assertIsNone(engine.update(0,[CandidateEvidence("A",0,.95)]).track_id)

    def test_ledger(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"reports.db"
            ledger = Ledger(path)
            report = dict(type="Class Start Report",event_at=800,status="Late")
            key = ledger.sync("A",[report])[0]["report_id"]
            ledger.amend(key,review_status="confirmed")
            ledger.sync("A",[report])
            updated = Ledger(path).sync("A",[dict(report,event_at=100,status="On time")])[0]
            self.assertEqual(updated["revision"],3)
            self.assertEqual(updated["review_status"],"pending")
            self.assertEqual(ledger.history(key)[0]["report"]["event_at"],800)

    def test_operating_point(self):
        from classpulse.evaluation import evaluate
        box = [0,0,4,4]
        row = dict(box=box,confidence=.7)
        frames = [dict(teacher_boxes=[box],teacher_predictions=[row,row],teacher_present=True),
                  dict(teacher_boxes=[],teacher_predictions=[row],teacher_present=None)]
        result = evaluate(frames)
        self.assertEqual(result['detections']['precision'],.5)
        self.assertEqual(result['detections']['recall'],1)
        self.assertEqual(result['coverage'],.5)

    def test_scenarios(self):
        from classpulse.scenarios import snapshot
        for name,status in [('grace-boundary','Started on time'),('late','Late start'),
                            ('deadline-boundary','Late start'),('after-deadline','Not attended')]:
            self.assertEqual(snapshot(name)['start_status'],status)
        self.assertEqual(snapshot('exactly-75-percent')['presence_ratio'],.75)

    def test_routes(self):
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        from classpulse.server import app
        with TemporaryDirectory() as tmp, patch('classpulse.server.ledger', Ledger(Path(tmp)/'db')):
            c = TestClient(app)
            record = c.get('/api/reports?source=demo&scenario=late').json()['reports'][0]
            base = '/api/reports/'+record['report_id']
            self.assertEqual(c.post(base+'/review',json={'status':'confirmed'}).status_code,200)
            for fmt in ['json','csv','html']:
                self.assertEqual(c.get(base+'/export?format='+fmt).status_code,200)
            self.assertEqual(len(c.get(base+'/history').json()),2)
            self.assertEqual(c.get('/api/demo?scenario=missing').status_code,404)

    def test_recorded_cli(self):
        import json
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from types import SimpleNamespace
        from classpulse import infer
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            from tests.recording_fixtures import scheduled_fixture
            _, ident, occurrence = scheduled_fixture(root, '09:01')
            video, weights = root/'fixture.mp4', root/'fixture.pt'
            video.touch()
            weights.touch()
            frame = SimpleNamespace(shape=(100,100,3))
            capture = Mock()
            capture.isOpened.return_value = True
            capture.get.side_effect = [1,0,1000,2000,3000]
            capture.read.side_effect = [(True,frame)]*4 + [(False,None)]
            cv = SimpleNamespace(VideoCapture=lambda *_:capture,CAP_FFMPEG=1,CAP_PROP_FPS=5,CAP_PROP_POS_MSEC=0)
            detector = SyntheticDetector({t:[Prediction(t,t,(0,0,20,20),'A','1','teacher',.8,'fixture')] for t in range(3)})
            output = StringIO()
            with patch.object(infer,'ROOT',root), patch.object(infer,'LocalDetector',return_value=detector), patch.dict('sys.modules',cv2=cv), patch('sys.argv',['infer','--approved','--recording-id',ident,'--occurrence-id',occurrence['lecture_id'],'--weights',str(weights)]):
                with redirect_stdout(output):
                    infer.main()
            self.assertIn('Inference model: fixture@local; device: mps', output.getvalue())
            snapshot = json.loads((root/'private-data/runtime/latest.json').read_text())
            self.assertEqual(snapshot['totals']['present'],1)
            self.assertEqual(snapshot['totals']['no_data'],56)
            self.assertEqual(sum(snapshot['totals'].values()),60)
            self.assertEqual(snapshot['frame']['teacher_present'],'N/A')
            capture.release.assert_called_once()

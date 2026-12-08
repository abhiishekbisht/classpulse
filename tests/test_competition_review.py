import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from classpulse.detectors import Frame, Prediction, SyntheticDetector
from classpulse.fusion import Fusion
from classpulse.policy import Lecture, State
from classpulse.reporting import ReportService
from classpulse.ledger import Ledger
from classpulse.session import Session

class CompetitionReviewTests(unittest.TestCase):
    def test_ambiguity_interrupts_person_only_inference(self):
        image=SimpleNamespace(shape=(100,100,3))
        def prediction(t,label,box):
            return Prediction(t,t,box,'mock','1',label,.9,'synthetic')
        a=(0,0,20,20); b=(60,0,80,20)
        teachers={t:[prediction(t,'teacher',a)] for t in range(3)}
        teachers[3]=[prediction(3,'teacher',a),prediction(3,'teacher',b)]
        people={4:[prediction(4,'person',a)]}
        with tempfile.TemporaryDirectory() as root:
            fusion=Fusion(SyntheticDetector(teachers),SyntheticDetector(people),cadence=1)
            result=Session(Path(root),6,1,fusion).run(Frame(t,t,image) for t in range(6))
            state=next(i['state'] for i in result['intervals'] if i['start']<=4<i['end'])
            self.assertEqual(state,'unknown')

    def test_absence_report_corrected_after_evidence(self):
        lecture=Lecture(); lecture.add(0,900,State.ABSENT)
        service=ReportService('session')
        first,=service.refresh(lecture,900)
        self.assertEqual(first.report['status'],'Not attended')
        lecture.add(900,901,State.PRESENT)
        corrected,=service.refresh(lecture,901)
        self.assertEqual(corrected.report['status'],'Needs review / no data')
        with tempfile.TemporaryDirectory() as root:
            ledger=Ledger(Path(root)/'db')
            old=dict(type='Class Start Report',status='Not attended',event_at=900,generated_at=900)
            key=ledger.sync('session',[old])[0]['report_id']
            ledger.sync('session',[corrected.report])
            self.assertEqual(len(Ledger(Path(root)/'db').history(key)),2)
            self.assertEqual(Ledger(Path(root)/'db').current('session')[0]['report']['status'],'Needs review / no data')

    def test_reports_are_scoped_to_session(self):
        with tempfile.TemporaryDirectory() as root:
            db=Ledger(Path(root)/'db')
            report=dict(type='Class Start Report',status='Late start',event_at=400,generated_at=401)
            first=db.sync('first',[report])[0]
            db.sync('second',[report])
            db.amend(first['report_id'],review_status='confirmed')
            self.assertEqual(db.current('second')[0]['review_status'],'pending')

    def test_report_keeps_session_lecture_and_source_mode_separate(self):
        with tempfile.TemporaryDirectory() as root:
            db=Ledger(Path(root)/'db')
            report=dict(type='Class Start Report',status='Late start',event_at=400,generated_at=401)
            db.sync('session-7',[report],lecture_id='lecture-physics-7',source_mode='recorded_neural')
            record,=db.current('session-7')
            self.assertEqual(record['session_id'],'session-7')
            self.assertEqual(record['lecture_id'],'lecture-physics-7')
            self.assertEqual(record['source_mode'],'recorded_neural')
            self.assertEqual(db.current('lecture-physics-7'),[])

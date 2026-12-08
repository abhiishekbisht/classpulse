import json
import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient

from classpulse import server
from classpulse.detectors import Frame
from classpulse.ledger import Ledger
from classpulse.monitor import DEMO, Monitor, fixture
from classpulse.session import Session, Phase
from classpulse.policy import Lecture, State


class PipelineTests(unittest.TestCase):
    def test_public_monitor_to_persisted_final_report(self):
        with TemporaryDirectory() as tmp:
            monitor = Monitor(Path(tmp))
            db = Ledger(monitor.runtime.parent/'reports.sqlite3')
            with patch.object(server,'monitor',monitor), patch.object(server,'ledger',db):
                client = TestClient(server.app)
                response = client.post('/api/monitor',json={'source':DEMO})
                self.assertEqual(response.status_code,202)
                monitor.worker.join(5)
                self.assertFalse(monitor.worker.is_alive())
                data = client.get('/api/monitor').json()
                self.assertEqual((data['lifecycle'],data['elapsed']),('COMPLETED',3300))
                self.assertTrue(data['scripted'])
                self.assertEqual(data['source_mode'],'synthetic_demo')
                self.assertEqual(data['lecture_id'],data['session_id'])
                if data['frame']['teacher_present']!='YES':
                    self.assertIsNone(data['frame']['bounding_box_xyxy'])
                events = client.get('/api/monitor/'+data['session_id']+'/events').json()
                self.assertEqual([(e['event_type'],e['source_timestamp']) for e in events],
                                 [('role_confirmed',0),('entry',1),('exit',6),('entry',9)])
                self.assertEqual(data['role_confirmed_at'],2)
                records = client.get('/api/reports?source=monitor').json()['reports']
                self.assertTrue(all(r['session_id']==data['session_id'] for r in records))
                self.assertTrue(all(r['source_mode']=='synthetic_demo' for r in records))
                self.assertTrue(all(r.get('published_at_utc') for r in records))
                early, = [r['report'] for r in records if r['report']['type']=='Early End Report']
                self.assertEqual((early['event_at'],early['return_at']),(6,9))
                self.assertTrue(any(r['report']['type']=='Final lecture summary' for r in records))
                self.assertEqual(data['totals']['no_data'],3285)
                self.assertEqual(sum(data['totals'].values()),3300)
                self.assertTrue(any(i['state']=='unknown' and i['start']<=4<i['end'] for i in data['intervals']))
                self.assertEqual(Monitor(Path(tmp)).status()['lifecycle'],'COMPLETED')
                self.assertIn('monitor-start',client.get('/').text)

    def test_failure_cancel_and_invalid_restart(self):
        with TemporaryDirectory() as tmp:
            frames,fusion,_=fixture()
            first=next(frames)
            session=Session(Path(tmp),3300,1,fusion)
            with self.assertRaises(ValueError):
                session.run([first,first])
            self.assertEqual(session.phase,Phase.FAILED)
            self.assertEqual(json.loads((Path(tmp)/'latest.json').read_text())['lifecycle'],'FAILED')
            with self.assertRaises(ValueError):
                session.run([])
            another=Session(Path(tmp),3300,1,fusion)
            another.cancel.set()
            self.assertEqual(another.run(frames)['lifecycle'],'CANCELLED')

    def test_event_cas_and_retry(self):
        with TemporaryDirectory() as tmp:
            db=Ledger(Path(tmp)/'db')
            args=('lecture','first','entry',2,4,'frame:4',{})
            self.assertEqual(db.event(*args),1)
            self.assertEqual(db.event(*args),1)
            revised=('lecture','first','entry',1,5,'frame:5',{})
            self.assertEqual(db.event(*revised,expected=1),2)
            with self.assertRaises(ValueError):
                db.event(*args)
            self.assertEqual(len(db.events('lecture')),2)

    def test_random_partitions(self):
        randomizer=random.Random(953)
        for _ in range(40):
            lecture=Lecture()
            points=sorted({0,3300,*[randomizer.uniform(0,3300) for _ in range(32)]})
            for start,end in zip(points,points[1:]):
                lecture.add(start,end,randomizer.choice(list(State)))
            result=lecture.snapshot(3300)
            self.assertAlmostEqual(sum(result['totals'].values()),3300)
            self.assertLessEqual(result['presence_ratio'],result['estimated_presence_ratio'])
            self.assertLessEqual(result['estimated_presence_ratio'],result['upper_ratio']+1e-12)

    def test_demo_matrix(self):
        from classpulse.monitor import extended_fixture
        with TemporaryDirectory() as tmp:
            for name,status in [('On time','Started on time'),('Late arrival','Late start'),
                                ('Absent first fifteen minutes','Not attended'),('Occlusion','Started on time'),
                                ('Exactly 75 percent','Late start'),('Camera failure','Started on time')]:
                with self.subTest(name=name):
                    frames,fusion,geometry=extended_fixture(name)
                    s=Session(Path(tmp),3300,1,fusion,geometry=geometry,scripted=True,preliminary=True).run(frames)
                    self.assertEqual(s['start_status'],status)
                    if name=='Exactly 75 percent':
                        self.assertEqual(s['presence_ratio'],.75)
                    if name=='Occlusion':
                        self.assertFalse(any(r['type']=='Early End Report' for r in s['reports']))
                    if name=='Camera failure':
                        self.assertEqual(s['totals']['no_data'],1500)

    def test_person_holds_only_inferred_time(self):
        from types import SimpleNamespace
        from classpulse.detectors import Prediction,SyntheticDetector
        from classpulse.fusion import Fusion
        image=SimpleNamespace(shape=(100,100,3))
        def script(label,times):
            return SyntheticDetector({i:[Prediction(i,i,(1,1,30,30),label,'1',label,.99,'mock')] for i in times})
        with TemporaryDirectory() as tmp:
            fusion=Fusion(script('teacher',range(3)),script('person',range(6)),cadence=1)
            result=Session(Path(tmp),6,1,fusion).run(Frame(i,i,image) for i in range(6))
            self.assertEqual(result['totals']['present'],1)
            self.assertEqual(result['totals']['inferred'],2)
            self.assertIsNone(result['frame']['confidence'])

    def test_budget_skips_secondary(self):
        from unittest.mock import Mock
        from classpulse.fusion import Fusion
        primary, secondary=Mock(),Mock()
        primary.predict.return_value=[]
        engine=Fusion(primary,secondary,clock=iter([0,2,2]).__next__,budget_seconds=1)
        engine.predict(Frame(0,0,None))
        secondary.predict.assert_not_called()

    def test_timetable_and_unavailable_model(self):
        with TemporaryDirectory() as tmp,patch.object(server,'ROOT',Path(tmp)),patch.object(server,'monitor',Monitor(Path(tmp))):
            c=TestClient(server.app)
            row=dict(room='204',teacher='Assigned name',start='09:00',end='09:55')
            self.assertEqual(c.put('/api/timetable',json=[row]).status_code,200)
            saved=c.get('/api/timetable').json()['entries'][0]
            self.assertEqual((saved['room'],saved['classroom_id'],saved['teacher'],saved['subject']),
                             ('204','204','Assigned name','Unspecified subject'))
            self.assertTrue(saved['lecture_id'])
            self.assertEqual(c.post('/api/monitor',json=dict(source='missing.mp4',approved=True)).status_code,422)

    def test_timetable_rejects_overlapping_classroom_slots_and_duplicate_ids(self):
        with TemporaryDirectory() as tmp,patch.object(server,'ROOT',Path(tmp)),patch.object(server,'monitor',Monitor(Path(tmp))):
            c=TestClient(server.app)
            common=dict(room='204',teacher='Assigned name',classroom_id='204',subject='Math',monitoring_mode='synthetic_demo')
            overlap=[dict(common,lecture_id='L1',start='09:00',end='09:55'),
                     dict(common,lecture_id='L2',start='09:45',end='10:30')]
            response=c.put('/api/timetable',json=overlap)
            self.assertEqual(response.status_code,422)
            duplicate=[dict(common,lecture_id='L1',start='09:00',end='09:55'),
                       dict(common,lecture_id='L1',start='10:00',end='10:30')]
            self.assertEqual(c.put('/api/timetable',json=duplicate).status_code,422)

    def test_timetable_metadata_flows_to_session_and_reports(self):
        from unittest.mock import Mock
        with TemporaryDirectory() as tmp,patch.object(server,'ROOT',Path(tmp)):
            stub=Mock()
            stub.start.return_value='session-1'
            with patch.object(server,'monitor',stub):
                c=TestClient(server.app)
                row=dict(lecture_id='L-7',room='204',classroom_id='C-204',teacher='Assigned instructor',
                         subject='Physics',start='09:00',end='09:55',source='On time',
                         camera_id='camera-a',monitoring_mode='synthetic_demo')
                self.assertEqual(c.put('/api/timetable',json=[row]).status_code,200)
                response=c.post('/api/monitor',json=dict(source='On time',device='cpu',timetable_slot=0))
                self.assertEqual(response.status_code,202)
                kwargs=stub.start.call_args.kwargs
                self.assertEqual(kwargs['assignment']['lecture_id'],'L-7')
                self.assertEqual(kwargs['assignment']['subject'],'Physics')
                self.assertEqual(kwargs['assignment']['classroom_id'],'C-204')
                self.assertEqual(kwargs['device'],'cpu')

    def test_duplicate_start_and_cooperative_stop(self):
        from threading import Event
        entered,release=Event(),Event()
        frames,fusion,geometry=fixture()
        def wait_for_cancel():
            entered.set()
            release.wait(2)
            yield next(frames)
        with TemporaryDirectory() as tmp,patch('classpulse.monitor.fixture',return_value=(wait_for_cancel(),fusion,geometry)):
            monitor=Monitor(Path(tmp))
            ident=monitor.start(DEMO,'',False,3300,'204')
            self.assertTrue(entered.wait(2))
            try:
                with self.assertRaises(RuntimeError):
                    monitor.start(DEMO,'',False,3300,'204')
                monitor.stop(ident)
            finally:
                release.set()
                monitor.worker.join(3)
            self.assertEqual(monitor.status()['lifecycle'],'CANCELLED')

    def test_policy_millisecond_boundaries(self):
        for observed,status in [(300,'Started on time'),(300.001,'Late start'),(900,'Late start')]:
            lecture=Lecture()
            lecture.confirm_arrival(observed,920)
            self.assertEqual(lecture.snapshot(920)['start_status'],status)
        for observed,status in [(2999.999,'Ended early'),(3000,'Ended on time')]:
            lecture=Lecture()
            lecture.confirm_exit(observed,3010)
            lecture.confirm_return(3100)
            self.assertEqual(lecture.snapshot(3300)['end_status'],status)

    def test_activation_requires_completed_epoch(self):
        from classpulse.activate import read_completed
        with TemporaryDirectory() as tmp:
            run=Path(tmp)
            (run/'results.csv').write_text('epoch,precision\n6,0.8\n')
            with self.assertRaises(ValueError):
                read_completed(run)

    def test_stale_producer_and_concurrent_reads(self):
        from concurrent.futures import ThreadPoolExecutor
        with TemporaryDirectory() as tmp:
            db=Ledger(Path(tmp)/'db')
            old=dict(type='Class Start Report',status='Not attended',event_at=900)
            new=dict(old,status='Late start',event_at=500)
            key=db.sync('s',[old])[0]['report_id']
            db.sync('s',[new])
            with ThreadPoolExecutor(max_workers=3) as pool:
                results=list(pool.map(lambda i: db.current('s') if i%2 else db.sync('s',[old]),range(8)))
            self.assertTrue(all(rows[0]['report']==new for rows in results))
            self.assertEqual(len(db.history(key)),2)

    def test_restarted_running_session_is_failed(self):
        with TemporaryDirectory() as tmp:
            manager=Monitor(Path(tmp))
            manager.runtime.mkdir(parents=True)
            (manager.runtime/'latest.json').write_text(json.dumps(dict(session_id='lost',lifecycle='RUNNING')))
            self.assertEqual(manager.status()['lifecycle'],'FAILED')

    def test_competing_presenter_and_seated_teacher(self):
        from classpulse.intelligence import TeacherIntelligence,CandidateEvidence
        resolver=TeacherIntelligence()
        for t in range(3):
            decision=resolver.update(t,[CandidateEvidence('seated',t,.95,role_hint=1)])
        self.assertEqual(decision.track_id,'seated')
        for t in range(3,6):
            # Person at the board has no teacher-class evidence.
            decision=resolver.update(t,[CandidateEvidence('seated',t,.95,role_hint=1),
                                        CandidateEvidence('presenter',t,0,teaching_zone=True)])
        self.assertEqual(decision.track_id,'seated')
        self.assertIsNone(resolver.update(30,[]).track_id)

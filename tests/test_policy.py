import unittest
from classpulse.policy import Lecture, State
from classpulse.demo import demo_snapshot

class PolicyTests(unittest.TestCase):
    def test_start_boundaries(self):
        for t, expected in [(0,'Started on time'),(300,'Started on time'),(300.01,'Late start'),(900,'Late start')]:
            with self.subTest(t=t):
                lecture = Lecture()
                lecture.confirm_arrival(t,t)
                self.assertEqual(lecture.snapshot(t)['start_status'],expected)

    def test_missing_not_absent(self):
        l=Lecture();l.add(0,900,State.NO_DATA);assert l.snapshot(900)['start_status']!='Not attended'

    def test_not_attended(self):
        l=Lecture();l.add(0,900,State.ABSENT);assert l.snapshot(900)['start_status']=='Not attended'

    def test_retro(self):
        l=Lecture();l.confirm_arrival(0,360);assert l.snapshot(360)['first_seen']==0
        assert l.snapshot(360)['start_status']=='Started on time'

    def test_early_and_return(self):
        l=Lecture();l.confirm_exit(1500,1505);l.confirm_exit(1500,1505);l.confirm_return(1800)
        s=l.snapshot(1800);assert len(s['reports'])==1 and s['reports'][0]['return_at']==1800

    def test_end_boundary(self):
        l=Lecture();l.add(0,3000,State.PRESENT);l.add(3000,3300,State.ABSENT);l.confirm_exit(3000,3001)
        assert l.snapshot(3300)['end_status']=='Ended on time'

    def test_threshold(self):
        l=Lecture();l.add(0,2475,State.PRESENT);l.add(2475,3300,State.ABSENT)
        assert l.snapshot(3300)['criterion']=='YES'

    def test_unknown_ratio(self):
        l=Lecture();l.add(0,2200,State.PRESENT);l.add(2200,3300,State.UNKNOWN)
        assert l.snapshot(3300)['criterion']=='PENDING / UNCERTAIN'

    def test_overlap(self):
        l=Lecture();l.add(0,10,State.PRESENT)
        with self.assertRaises(ValueError):l.add(5,20,State.ABSENT)

    def test_demo(self):
        s=demo_snapshot();assert s['totals']['present']==2760 and s['end_status']=='Ended early'

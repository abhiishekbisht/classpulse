import unittest

from classpulse.policy import Lecture, Policy, State
from classpulse.reporting import ReportService
from ml.m4_lecture_eval import run


class M4LectureIntelligenceTests(unittest.TestCase):
    def test_documented_punctuality_boundaries_are_inclusive(self):
        for t, expected in ((0, 'Started on time'), (300, 'Started on time'),
                            (300.001, 'Late start'), (900, 'Late start')):
            lecture = Lecture(); lecture.confirm_arrival(t, t)
            self.assertEqual(lecture.snapshot(900)['start_status'], expected)

    def test_physical_arrival_at_deadline_wins_over_absence_decision(self):
        lecture = Lecture(); lecture.add(0, 900, State.ABSENT)
        lecture.confirm_arrival(900, 900)
        self.assertEqual(lecture.snapshot(900)['start_status'], 'Late start')

    def test_arrival_after_deadline_does_not_rewrite_deadline_decision(self):
        lecture = Lecture(Policy(duration=1200)); lecture.add(0, 900, State.ABSENT)
        service = ReportService('late-after-deadline')
        initial, = service.refresh(lecture, 900)
        self.assertEqual(initial.report['status'], 'Not attended')
        lecture.add(900, 901, State.ABSENT)
        lecture.add(901, 902, State.PRESENT)
        lecture.confirm_arrival(901, 902)
        current, = service.refresh(lecture, 902)
        self.assertEqual(current.report['status'], 'Not attended')
        self.assertEqual(current.report['event_at'], 900)
        self.assertEqual(current.report['generated_at'], 900)

    def test_late_confirmation_corrects_deadline_report_using_observed_time(self):
        lecture = Lecture(Policy(duration=1200)); lecture.add(0, 900, State.ABSENT)
        lecture.confirm_arrival(899, 905)
        service = ReportService('retro-arrival')
        initial, = service.refresh(lecture, 900)
        self.assertEqual(initial.report['status'], 'Not attended')
        corrected, = service.refresh(lecture, 905)
        self.assertEqual(corrected.report['status'], 'Late start')
        self.assertEqual((corrected.report['event_at'], corrected.report['generated_at']), (899, 905))

    def test_confirmation_after_deadline_preserves_observed_arrival_time(self):
        lecture = Lecture(Policy(duration=1200)); lecture.add(0, 900, State.ABSENT)
        lecture.confirm_arrival(899, 905)
        snapshot = lecture.snapshot(905)
        self.assertEqual(snapshot['start_status'], 'Late start')
        self.assertEqual((snapshot['reports'][0]['event_at'], snapshot['reports'][0]['generated_at']), (899, 905))

    def test_boundary_departure_is_not_early_but_pre_boundary_is(self):
        p = Policy(duration=3300)
        for t, status in ((2999.999, 'Ended early'), (3000, 'Ended on time'), (3000.001, 'Ended on time')):
            lecture = Lecture(p); lecture.confirm_exit(t, t)
            self.assertEqual(lecture.snapshot(3300)['end_status'], status)

    def test_exact_threshold_and_adjacent_values(self):
        for seconds, expected in ((2474.999, 'NO'), (2475, 'YES'), (2475.001, 'YES')):
            lecture = Lecture(); lecture.add(0, seconds, State.PRESENT); lecture.add(seconds, 3300, State.ABSENT)
            self.assertEqual(lecture.snapshot(3300)['criterion'], expected)

    def test_independent_synthetic_oracle_reports_zero_arithmetic_error(self):
        result = run()
        summary = result['summary']
        self.assertEqual(summary['punctuality_correct'], summary['punctuality_denominator'])
        self.assertEqual(summary['arrival_mae_seconds'], 0)
        self.assertEqual(summary['departure_mae_seconds'], 0)
        self.assertEqual(summary['return_mae_seconds'], 0)
        self.assertEqual(summary['presence_duration_mae_seconds'], 0)
        self.assertEqual(summary['presence_ratio_mae_percentage_points'], 0)
        self.assertEqual(result['scenario_denominators'], dict(total=10, arrival=8, departure=2, return_event=1))

    def test_interval_accounting_conserves_scheduled_duration(self):
        lecture = Lecture(); lecture.add(0, 700, State.PRESENT); lecture.add(700, 1000, State.UNKNOWN)
        lecture.add(1000, 3300, State.ABSENT)
        totals = lecture.snapshot(3300)['totals']
        self.assertEqual(sum(totals.values()), 3300)
        self.assertEqual(totals['present'] + totals['unknown'] + totals['absent'], 3300)


if __name__ == '__main__':
    unittest.main()

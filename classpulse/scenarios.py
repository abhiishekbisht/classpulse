"""Deterministic schedule and coverage fixtures for the operator demonstration."""
from .demo import demo_snapshot
from .policy import Lecture, State

ARRIVALS = {'on-time': 120, 'grace-boundary': 300, 'late': 301,
            'deadline-boundary': 900, 'after-deadline': 901, 'absent': None,
            'already-inside': 0, 'exactly-75-percent': 825}


def snapshot(name: str):
    if name == 'early-return':
        return demo_snapshot()
    lecture = Lecture()
    duration = lecture.policy.duration
    arrival = ARRIVALS[name]
    if arrival is None:
        lecture.add(0,duration,State.ABSENT)
    else:
        if arrival:
            lecture.add(0,arrival,State.ABSENT)
        lecture.add(arrival,duration,State.PRESENT)
        lecture.confirm_arrival(arrival,arrival+2)
    return dict(lecture.snapshot(duration),session_id='synthetic-'+name,mode='SIMULATED DEMO',
                room='Simulation room',teacher='Synthetic teacher role',schedule='55-minute fixture',
                model='Synthetic timeline',frame=dict(teacher_present='N/A',confidence=None))

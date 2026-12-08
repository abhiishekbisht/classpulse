from .policy import Lecture, State

def demo_snapshot():
    lecture=Lecture()
    for start,end,state in [(0,120,State.ABSENT),(120,1500,State.PRESENT),(1500,1800,State.ABSENT),(1800,3180,State.PRESENT),(3180,3300,State.ABSENT)]:
        lecture.add(start,end,state)
    lecture.confirm_arrival(120,150)
    lecture.confirm_exit(1500,1503)
    lecture.confirm_return(1800)
    lecture.confirm_exit(3180,3183)
    result=lecture.snapshot(3300)
    result.update(session_id='synthetic-demo',mode='SIMULATED DEMO',room='Room 204',teacher='Assigned instructor (example)',schedule='09:00–09:55',frame={'teacher_present':'N/A','confidence':None},model='Synthetic timeline — no model executed')
    return result

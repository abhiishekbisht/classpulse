"""Pure, timestamp-based lecture rules. Times are seconds from scheduled start."""
from dataclasses import dataclass, field
from math import isfinite

from .presence import PresenceInterval, State, SUPPORTED, interval_totals, official_seconds

@dataclass(frozen=True)
class Policy:
    duration: float = 3300
    grace: float = 300
    attendance_deadline: float = 900
    end_grace: float = 300
    minimum_ratio: float = .75

    def __post_init__(self):
        if not (isfinite(self.duration) and self.duration > 0 and 0 <= self.grace <= self.attendance_deadline <= self.duration and
                0 <= self.end_grace <= self.duration and 0 <= self.minimum_ratio <= 1):
            raise ValueError('Invalid lecture policy')

@dataclass(frozen=True)
class Interval:
    start: float
    end: float
    state: State

@dataclass
class Lecture:
    policy: Policy = field(default_factory=Policy)
    intervals: list[Interval] = field(default_factory=list)
    exits: list[dict] = field(default_factory=list)
    revisions: list[dict] = field(default_factory=list)
    first_seen: float | None = None
    confirmed_at: float | None = None

    def add(self, start: float, end: float, state: State):
        if not 0 <= start < end <= self.policy.duration:
            raise ValueError('Interval outside lecture or empty')
        last = self.intervals[-1].end if self.intervals else 0
        if start < last:
            raise ValueError('Overlapping or out-of-order intervals')
        if start > last:
            self.intervals.append(Interval(last, start, State.UNKNOWN))
        if self.intervals and self.intervals[-1].state == state and self.intervals[-1].end == start:
            self.intervals[-1] = Interval(self.intervals[-1].start, end, state)
        else:
            self.intervals.append(Interval(start, end, state))

    def confirm_arrival(self, observed: float, confirmed: float):
        if not 0 <= observed <= confirmed <= self.policy.duration:
            raise ValueError('Invalid arrival timestamp')
        if self.first_seen is None or observed < self.first_seen:
            self.first_seen, self.confirmed_at = observed, confirmed

    def confirm_exit(self, observed: float, confirmed: float):
        if not 0 <= observed <= confirmed <= self.policy.duration:
            raise ValueError('Invalid exit timestamp')
        if not any(x['at'] == observed for x in self.exits):
            self.exits.append({'at': observed, 'confirmed_at': confirmed, 'return_at': None, 'return_confirmed_at': None})

    def confirm_return(self, observed: float, confirmed: float | None = None):
        if not 0 <= observed <= self.policy.duration:
            raise ValueError('Invalid return timestamp')
        if confirmed is not None and not observed <= confirmed <= self.policy.duration:
            raise ValueError('Invalid return confirmation timestamp')
        for item in reversed(self.exits):
            if item['return_at'] is None and observed >= item['at']:
                item['return_at'] = observed
                item['return_confirmed_at'] = confirmed if confirmed is not None else observed
                break

    def snapshot(self, now: float) -> dict:
        p = self.policy
        if not 0 <= now <= p.duration:
            raise ValueError('Invalid elapsed time')
        timeline: list[PresenceInterval] = [
            {"start": i.start, "end": min(i.end, now), "state": i.state.value}
            for i in self.intervals if i.start < now
        ]
        totals = interval_totals(timeline)
        known_seconds = sum(float(value) for value in totals.values() if isinstance(value, (int, float)))
        totals['unknown'] += max(0, now - known_seconds)
        window_end = min(now, p.attendance_deadline)
        unknown_start = float(sum(max(0, min(i.end, window_end)-i.start) for i in self.intervals if i.state in (State.UNKNOWN, State.NO_DATA)))
        covered_start = float(sum(max(0, min(i.end, window_end)-i.start) for i in self.intervals))
        unknown_start += max(0, window_end-covered_start)
        reports = []
        seen = self.first_seen if self.confirmed_at is not None and self.confirmed_at <= now else None
        if seen is not None and seen <= p.attendance_deadline:
            start_status = 'Started on time' if seen <= p.grace else 'Late start'
            if start_status == 'Late start':
                reports.append({'type':'Class Start Report','status':start_status,'event_at':seen,'confirmed_at':self.confirmed_at,'generated_at':self.confirmed_at,'actual_start':seen,'minutes_late':seen/60 if seen > p.grace else 0.0})
        elif now >= p.attendance_deadline:
            start_status = 'Not attended' if unknown_start <= 1e-6 and not any(i.state in SUPPORTED and i.start <= p.attendance_deadline for i in self.intervals) else 'Needs review / no data'
            if start_status == 'Not attended':
                reports.append({'type':'Class Start Report','status':start_status,'event_at':p.attendance_deadline,'confirmed_at':None,'generated_at':p.attendance_deadline,'actual_start':'Not attended','minutes_late':None})
        else:
            start_status = 'Awaiting teacher / verification'
        early = [x for x in self.exits if x['at'] < p.duration-p.end_grace and x['confirmed_at'] <= now]
        for x in early:
            ret_visible = x['return_at'] is not None and x['return_at'] <= now and (x.get('return_confirmed_at') is None or x['return_confirmed_at'] <= now)
            reports.append({'type':'Early End Report','status':'Ended early','event_at':x['at'],'confirmed_at':x['confirmed_at'],'generated_at':x['confirmed_at'],'actual_end':x['at'],'minutes_early':(p.duration-x['at'])/60,'return_at':x['return_at'] if ret_visible else None,'return_confirmed_at':x.get('return_confirmed_at') if ret_visible else None})
        if early:
            end_status = 'Ended early'
        elif any(x['at'] >= p.duration-p.end_grace and x['confirmed_at'] <= now for x in self.exits):
            end_status = 'Ended on time'
        elif now < p.duration:
            end_status = 'In progress'
        elif any(i.state in SUPPORTED and i.start <= p.duration-p.end_grace <= i.end for i in self.intervals) and totals['unknown']+totals['no_data'] <= 1e-6:
            end_status = 'Ended on time'
        else:
            end_status = 'Needs review / no data'
        ratio = official_seconds(totals)/p.duration
        upper = (official_seconds(totals)+totals['unknown']+totals['no_data']+p.duration-now)/p.duration
        criterion = 'YES' if ratio >= p.minimum_ratio else 'NO' if upper < p.minimum_ratio else 'PENDING / UNCERTAIN'
        return {'elapsed':now,'duration':p.duration,'totals':totals,'presence_ratio':ratio,'estimated_presence_ratio':ratio,'upper_ratio':upper,'criterion':criterion,'start_status':start_status,'end_status':end_status,'first_seen':seen,'confirmed_at':self.confirmed_at if seen is not None else None,'reports':reports,'intervals':[{'start':i.start,'end':min(i.end,now),'state':i.state.value} for i in self.intervals if i.start<now]}

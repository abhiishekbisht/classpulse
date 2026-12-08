"""Stateless behavior summaries derived from the tracker's existing bounded history."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Iterable


@dataclass(frozen=True)
class BehavioralFeatures:
    available: bool
    reason: str
    observation_count: int = 0
    valid_intervals: int = 0
    excluded_gap_count: int = 0
    normalized_net_displacement: float | None = None
    normalized_trajectory_length: float = 0.0
    mean_image_velocity_diagonals_per_second: float | None = None
    movement_duration_seconds: float = 0.0
    total_stationary_observed_seconds: float = 0.0
    stationary_duration_seconds: float = 0.0
    direction_changes: int = 0
    reversals: int = 0
    spatial_coverage_cells: int = 0
    last_observation_timestamp: float | None = None
    freshness_seconds: float | None = None
    reliability: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def extract_behavioral_features(observations: Iterable, *, width: int, height: int,
                                timestamp: float, max_gap_seconds: float = 2.5,
                                max_observations: int = 256,
                                continuity_reliable: bool = True,
                                occlusion_fraction: float = 0.0) -> BehavioralFeatures:
    """Summarize only observed within-gap motion; distances are image-diagonal units.

    This function stores no history. It reads the track's already bounded observations,
    filters center jitter using a person-box-scaled deadband, and never joins trajectory
    segments across a missing-observation gap.
    """
    if (width <= 0 or height <= 0 or not math.isfinite(timestamp) or timestamp < 0
            or not math.isfinite(max_gap_seconds) or max_gap_seconds <= 0
            or max_observations < 1 or not math.isfinite(occlusion_fraction)
            or not 0 <= occlusion_fraction <= 1):
        raise ValueError("invalid behavior feature inputs")
    rows=list(observations)[-max_observations:]
    if not rows:
        return BehavioralFeatures(False,"insufficient_track_history")
    last_timestamp=float(rows[-1].timestamp)
    freshness=max(0.0,timestamp-last_timestamp)
    if freshness>max_gap_seconds:
        return BehavioralFeatures(False,"behavior_evidence_stale",len(rows),
                                  last_observation_timestamp=last_timestamp,freshness_seconds=freshness)
    if not continuity_reliable:
        return BehavioralFeatures(False,"unreliable_track_continuity",len(rows),
                                  last_observation_timestamp=last_timestamp,freshness_seconds=freshness)
    if len(rows)<2:
        return BehavioralFeatures(False,"insufficient_contiguous_observations",len(rows),
                                  last_observation_timestamp=last_timestamp,freshness_seconds=freshness)

    diagonal=math.hypot(width,height)
    points=[]
    for row in rows:
        x1,y1,x2,y2=map(float,row.box)
        if not all(math.isfinite(v) for v in (x1,y1,x2,y2)) or x2<=x1 or y2<=y1:
            continue
        points.append((float(row.timestamp),((x1+x2)/(2*width),(y1+y2)/(2*height)),
                       math.hypot(x2-x1,y2-y1),
                       .7 if x1<=0 or y1<=0 or x2>=width or y2>=height else 1.0))
    if len(points)<2:
        return BehavioralFeatures(False,"insufficient_valid_boxes",len(rows),
                                  last_observation_timestamp=last_timestamp,freshness_seconds=freshness)

    valid_intervals=excluded=direction_changes=reversals=0
    path=delta_x=delta_y=movement=stationary=stationary_run=0.0
    speeds=[]; previous_direction=None
    coverage=set()
    for _,(x,y),_,_ in points:
        coverage.add((min(4,int(max(0,min(1,x))*5)),min(4,int(max(0,min(1,y))*5))))
    for previous,current in zip(points,points[1:]):
        t0,p0,box0,_=previous; t1,p1,box1,_=current
        dt=t1-t0
        if dt<=0:
            excluded+=1; previous_direction=None; stationary_run=0.0
            continue
        if dt>max_gap_seconds:
            excluded+=1; previous_direction=None; stationary_run=0.0
            continue
        valid_intervals+=1
        dx=(p1[0]-p0[0])*width/diagonal
        dy=(p1[1]-p0[1])*height/diagonal
        distance=math.hypot(dx,dy)
        deadband=max(1.5/diagonal,.08*((box0+box1)/2)/diagonal)
        if distance<=deadband:
            stationary+=dt; stationary_run+=dt; previous_direction=None
            continue
        path+=distance; delta_x+=dx; delta_y+=dy
        movement+=dt; speeds.append(distance/dt)
        stationary_run=0.0
        direction=(dx/distance,dy/distance)
        if previous_direction:
            dot=max(-1.0,min(1.0,previous_direction[0]*direction[0]+previous_direction[1]*direction[1]))
            angle=math.acos(dot)
            if angle>=math.radians(60): direction_changes+=1
            if angle>=math.radians(135): reversals+=1
        previous_direction=direction

    net=math.hypot(delta_x,delta_y) if not excluded else None
    trunc_quality=sum(row[3] for row in points)/len(points)
    occlusion_quality=1.0-.5*occlusion_fraction
    reliability=max(0.0,min(1.0,trunc_quality*occlusion_quality))
    if not valid_intervals:
        return BehavioralFeatures(False,"no_observed_within_gap_motion",len(rows),0,excluded,
                                  last_observation_timestamp=last_timestamp,freshness_seconds=freshness,reliability=reliability)
    return BehavioralFeatures(True,"behavior_diagnostic_only",len(points),valid_intervals,excluded,
        normalized_net_displacement=net,normalized_trajectory_length=path,
        mean_image_velocity_diagonals_per_second=(path/movement if movement else 0.0),
        movement_duration_seconds=movement,total_stationary_observed_seconds=stationary,
        stationary_duration_seconds=stationary_run,
        direction_changes=direction_changes,reversals=reversals,
        spatial_coverage_cells=len(coverage),last_observation_timestamp=last_timestamp,
        freshness_seconds=freshness,reliability=reliability)

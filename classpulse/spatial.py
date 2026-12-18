"""Bounded, source-time classroom spatial evidence for tracked candidates."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

from .calibration import CameraCalibration, Point, Polygon


def box_footpoint(box: tuple[float,float,float,float], width: int, height: int) -> tuple[Point,float]:
    """Normalize bottom-center; clipped image-edge boxes receive lower reliability."""
    if width <= 0 or height <= 0 or len(box) != 4 or any(not math.isfinite(v) for v in box):
        raise ValueError("box and frame dimensions must be finite and positive")
    left,top,right,bottom=box
    if right <= left or bottom <= top: raise ValueError("box geometry must have positive area")
    reliability=.7 if left <= 0 or top <= 0 or right >= width or bottom >= height else 1.0
    return ((min(1,max(0,(left+right)/(2*width))),min(1,max(0,bottom/height))),reliability)


def _inside_fraction(poly: Polygon, box: tuple[float,float,float,float]) -> float:
    # Conservative grid estimate is diagnostic only, never metric distance.
    x1,y1,x2,y2=box
    if x2<=x1 or y2<=y1: return 0.0
    hits=0; total=25
    for iy in range(5):
        for ix in range(5):
            p=(x1+(ix+.5)*(x2-x1)/5,y1+(iy+.5)*(y2-y1)/5)
            hits+=CameraCalibration.contains(poly,p)
    return hits/total


def _distance_to_polygon(point: Point, polygon: Polygon | None) -> float | None:
    if not polygon: return None
    if CameraCalibration.contains(polygon,point): return 0.0
    distances=[]
    for a,b in zip(polygon,polygon[1:]+polygon[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        f=max(0,min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy)))
        distances.append(math.hypot(point[0]-(a[0]+f*dx),point[1]-(a[1]+f*dy)))
    return min(distances)


@dataclass(frozen=True)
class SpatialEvidence:
    available: bool
    reason: str
    point: Point | None = None
    zone_membership: tuple[str,...] = ()
    time_in_zones: dict[str,float] | None = None
    transitions: tuple[tuple[str,str,float],...] = ()
    distance_to_teaching_area_image: float | None = None
    distance_to_student_area_image: float | None = None
    entry_exit_proximity_image: float | None = None
    student_area: bool = False
    occlusion_fraction: float = 0.0
    freshness_seconds: float | None = None
    reliability: float = 0.0


class SpatialContext:
    """Extract normalized image-space region evidence with bounded elapsed-time history."""
    def __init__(self, calibration: CameraCalibration | None, *, camera_id: str | None = None,
                 max_history: int = 256, max_gap_seconds: float = 2.5):
        if max_history < 1 or not math.isfinite(max_gap_seconds) or max_gap_seconds <= 0:
            raise ValueError("spatial history and gap bounds must be positive")
        self.calibration=calibration
        self.camera_id=camera_id
        self.max_history=max_history
        self.max_gap_seconds=max_gap_seconds
        self._samples: dict[str,deque] = {}
        self._last_seen: dict[str,float] = {}
        if calibration is None: self.available,self.reason=False,"calibration_unavailable"
        else: self.available,self.reason=calibration.usable(camera_id=camera_id)

    def observe(self, track_id: str, timestamp: float, box: tuple[float,float,float,float],
                width: int, height: int) -> SpatialEvidence:
        if not self.available:
            return SpatialEvidence(False,self.reason)
        cal=self.calibration
        if cal is None:
            return SpatialEvidence(False, "calibration_unavailable")
        point,reliability=box_footpoint(box,width,height)
        zones={"teaching_zone":cal.teaching_zone,"teacher_desk":cal.teacher_desk,
               "seating_zone":cal.seating_zone,"classroom_boundary":cal.classroom_boundary,
               "entry_exit_doorway":cal.entry_exit_doorway}
        zones.update({f"student_seating_{i}":p for i,p in enumerate(cal.student_seating_areas)})
        zones.update({f"movement_corridor_{i}":p for i,p in enumerate(cal.movement_corridors)})
        memberships=tuple(name for name,poly in zones.items() if poly and cal.contains(poly,point))
        history=self._samples.setdefault(track_id,deque(maxlen=self.max_history))
        if history and timestamp <= history[-1][0]:
            return SpatialEvidence(False,"spatial_evidence_out_of_order",point,memberships,reliability=0)
        if history and timestamp-history[-1][0] > self.max_gap_seconds: history.clear()
        transitions=[]; zone_delta={}
        if history and memberships != history[-1][1]:
            before=set(history[-1][1]); after=set(memberships)
            for leaving in sorted(before-after):
                for entering in sorted(after-before): transitions.append((leaving,entering,timestamp))
        dt=timestamp-history[-1][0] if history else 0.0
        if history:
            zone_delta={name:dt for name in history[-1][1]}
        history.append((timestamp,memberships,zone_delta))
        self._last_seen[track_id]=timestamp
        totals: dict[str,float]={name:float(sum(row[2].get(name,0.0) for row in history)) for name in zones}
        dist=_distance_to_polygon(point,cal.teaching_zone)
        student_polys=cal.student_seating_areas or ((cal.seating_zone,) if cal.seating_zone else ())
        student_dist=min((d for p in student_polys if (d:=_distance_to_polygon(point,p)) is not None),default=None)
        doorway_dist=_distance_to_polygon(point,cal.entry_exit_doorway)
        normalized_box=(box[0]/width,box[1]/height,box[2]/width,box[3]/height)
        occlusion=max((_inside_fraction(p,normalized_box) for p in cal.occlusion_areas),default=0.0)
        age=0.0
        return SpatialEvidence(available=True,reason="spatial_evidence_available",point=point,
            zone_membership=memberships,time_in_zones=totals,transitions=tuple(transitions),
            distance_to_teaching_area_image=dist,distance_to_student_area_image=student_dist,
            entry_exit_proximity_image=doorway_dist,student_area=bool(cal.in_seating_zone(point)),
            occlusion_fraction=occlusion,freshness_seconds=age,reliability=reliability)

    def invalidate(self, track_id: str) -> None:
        self._samples.pop(track_id,None)
        self._last_seen.pop(track_id,None)

    def freshness(self, track_id: str, timestamp: float) -> float | None:
        last=self._last_seen.get(track_id)
        return max(0.0,timestamp-last) if last is not None else None

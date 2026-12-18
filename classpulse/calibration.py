"""Resolution-independent room geometry and conservative doorway events."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import json
from pathlib import Path
from typing import Any
import math

Point = tuple[float, float]
Polygon = tuple[Point, ...]


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _segments_intersect(a: Point, b: Point, c: Point, d: Point) -> bool:
    o1, o2, o3, o4 = (_orientation(a,b,c), _orientation(a,b,d),
                      _orientation(c,d,a), _orientation(c,d,b))
    return o1*o2 < -1e-12 and o3*o4 < -1e-12


def _polygons_overlap(a: Polygon, b: Polygon) -> bool:
    if any(CameraCalibration.contains(b,p) for p in a) or any(CameraCalibration.contains(a,p) for p in b):
        return True
    return any(_segments_intersect(a1,a2,b1,b2)
               for a1,a2 in zip(a,a[1:]+a[:1]) for b1,b2 in zip(b,b[1:]+b[:1]))


def _polygon(value: Any, name: str) -> Polygon:
    if not isinstance(value, (list, tuple)) or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in value):
        raise ValueError(f"{name} needs coordinate pairs")
    try:
        points = tuple((float(p[0]), float(p[1])) for p in value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} coordinates must be finite numbers") from exc
    if len(points) < 3 or any(not math.isfinite(v) or not 0 <= v <= 1 for p in points for v in p):
        raise ValueError(f"{name} must have at least 3 normalized points in [0, 1]")
    if len(set(points)) != len(points):
        raise ValueError(f"{name} must not repeat vertices")
    edges = list(zip(points, points[1:] + points[:1]))
    area2 = sum(a[0]*b[1]-b[0]*a[1] for a,b in edges)
    if abs(area2) < 1e-10:
        raise ValueError(f"{name} must enclose a non-zero area")
    n = len(edges)
    for i, (a,b) in enumerate(edges):
        for j, (c,d) in enumerate(edges):
            if j <= i or j in {(i+1)%n, (i-1)%n}:
                continue
            if _segments_intersect(a,b,c,d):
                raise ValueError(f"{name} must not self-intersect")
    return points


@dataclass(frozen=True)
class DirectionalLine:
    start: Point
    end: Point
    positive_direction: str = "entry"

    def __post_init__(self) -> None:
        if len(self.start) != 2 or len(self.end) != 2:
            raise ValueError("Each line endpoint needs two coordinates")
        if any(not math.isfinite(c) or not 0 <= c <= 1 for p in (self.start, self.end) for c in p):
            raise ValueError("line coordinates must be finite and normalized")
        if self.start == self.end or self.positive_direction not in {"entry", "exit"}:
            raise ValueError("line requires distinct endpoints and entry/exit direction")

    def signed_side(self, point: Point) -> float:
        return ((self.end[0]-self.start[0])*(point[1]-self.start[1])
                - (self.end[1]-self.start[1])*(point[0]-self.start[0]))

    def crossing(self, previous: Point, current: Point) -> str | None:
        if self.intersection(previous,current) is None:
            return None
        before, after = self.signed_side(previous), self.signed_side(current)
        direction = "entry" if before < after else "exit"
        if self.positive_direction == "exit":
            direction = "exit" if direction == "entry" else "entry"
        return direction

    def intersection(self, previous: Point, current: Point) -> Point | None:
        before,after=self.signed_side(previous),self.signed_side(current)
        if before==0 or after==0 or before*after>=0: return None
        fraction=before/(before-after)
        intersection=tuple(a+fraction*(b-a) for a,b in zip(previous,current))
        if any(x<min(a,b)-1e-9 or x>max(a,b)+1e-9
               for x,a,b in zip(intersection,self.start,self.end)): return None
        return intersection[0], intersection[1]


@dataclass(frozen=True)
class CameraCalibration:
    teaching_zone: Polygon | None
    seating_zone: Polygon | None
    entrance_exit_line: DirectionalLine | None
    teacher_desk: Polygon | None = None
    student_seating_areas: tuple[Polygon, ...] = ()
    movement_corridors: tuple[Polygon, ...] = ()
    entry_exit_doorway: Polygon | None = None
    classroom_boundary: Polygon | None = None
    occlusion_areas: tuple[Polygon, ...] = ()
    calibration_id: str = "legacy-unidentified"
    camera_id: str | None = None
    valid_until: str | None = None
    overlaps: tuple[tuple[str, str], ...] = ()
    board_area: Polygon | None = None
    ignore_regions: tuple[Polygon, ...] = ()
    reference_signature: str | None = None

    @classmethod
    def from_file(cls, path: Path) -> "CameraCalibration":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "CameraCalibration":
        if not isinstance(value, dict):
            raise ValueError("calibration must be a JSON object")
        line_value = value.get("entrance_exit_line")
        line = None
        if line_value is not None:
            if not isinstance(line_value, dict):
                raise ValueError("entrance_exit_line must be an object")
            line = DirectionalLine(tuple(line_value["start"]), tuple(line_value["end"]),
                                   line_value.get("positive_direction", "entry"))
        def optional(name):
            return _polygon(value[name], name) if value.get(name) is not None else None
        def multiple(name):
            raw = value.get(name, [])
            if not isinstance(raw, list):
                raise ValueError(f"{name} must be a list of polygons")
            return tuple(_polygon(item, f"{name}[{i}]") for i,item in enumerate(raw))
        teaching = _polygon(value["teaching_zone"], "teaching_zone") if value.get("teaching_zone") is not None else None
        seating = _polygon(value["seating_zone"], "seating_zone") if value.get("seating_zone") is not None else None
        if teaching is None and seating is None and not any(value.get(k) for k in
                ("teacher_desk", "board_area", "student_seating_areas", "movement_corridors", "entry_exit_doorway", "classroom_boundary", "occlusion_areas", "ignore_regions")):
            raise ValueError("calibration must define at least one room region")
        overlaps = value.get("overlaps", [])
        if not isinstance(overlaps, list):
            raise ValueError("overlaps must explicitly list intentional zone overlaps")
        allowed = set()
        for pair in overlaps:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(isinstance(x,str) and x for x in pair):
                raise ValueError("each intentional overlap must name two zones")
            allowed.add(tuple(sorted(pair)))
        camera_id = value.get("camera_id")
        calibration_id = value.get("calibration_id", "legacy-unidentified")
        valid_until = value.get("valid_until")
        for label, item in (("camera_id",camera_id), ("calibration_id",calibration_id)):
            if item is not None and (not isinstance(item,str) or not item.strip()):
                raise ValueError(f"{label} must be a non-empty string")
        if valid_until is not None:
            try: date.fromisoformat(valid_until)
            except (TypeError, ValueError) as exc: raise ValueError("valid_until must be an ISO date") from exc
        single={k:v for k,v in (("teaching_zone",teaching),("teacher_desk",optional("teacher_desk")),
                 ("board_area",optional("board_area")),
                 ("seating_zone",seating),("entry_exit_doorway",optional("entry_exit_doorway")),
                 ("classroom_boundary",optional("classroom_boundary"))) if v is not None}
        multi={"student_seating_areas":multiple("student_seating_areas"),
               "movement_corridors":multiple("movement_corridors"),"occlusion_areas":multiple("occlusion_areas"),
               "ignore_regions":multiple("ignore_regions")}
        all_polys={**single,**{f"{name}[{i}]":p for name,items in multi.items() for i,p in enumerate(items)}}
        actual={tuple(sorted((n1,n2))) for i,(n1,p1) in enumerate(all_polys.items())
                for n2,p2 in list(all_polys.items())[i+1:]
                if "classroom_boundary" not in (n1,n2) and _polygons_overlap(p1,p2)}
        if int(value.get("schema_version",1)) >= 2:
            if not value.get("camera_id") or not value.get("calibration_id"):
                raise ValueError("version 2 calibration requires camera_id and calibration_id")
            boundary=single.get("classroom_boundary")
            if boundary:
                for name,poly in all_polys.items():
                    if name=="classroom_boundary": continue
                    samples=list(poly)+[((a[0]+b[0])/2,(a[1]+b[1])/2)
                                        for a,b in zip(poly,poly[1:]+poly[:1])]
                    if any(not cls.contains(boundary,p) for p in samples):
                        raise ValueError(f"{name} must lie inside classroom_boundary")
            undeclared=actual-allowed
            if undeclared:
                raise ValueError("declare intentional zone overlaps in overlaps: " + ", ".join("/".join(x) for x in sorted(undeclared)))
        return cls(teaching, seating, line, single.get("teacher_desk"), multi["student_seating_areas"],
                   multi["movement_corridors"], single.get("entry_exit_doorway"),
                   single.get("classroom_boundary"), multi["occlusion_areas"],
                   calibration_id, camera_id, valid_until, tuple(sorted(allowed)),
                   board_area=single.get("board_area"), ignore_regions=multi["ignore_regions"],
                   reference_signature=value.get("reference_signature"))

    def to_dict(self) -> dict[str, Any]:
        def serial(poly): return [list(p) for p in poly] if poly else None
        schema_version = 2 if self.camera_id and self.calibration_id != "legacy-unidentified" else 1
        value = {"schema_version":schema_version,"coordinate_space":"normalized_0_to_1", "calibration_id":self.calibration_id,
                 "camera_id":self.camera_id, "valid_until":self.valid_until,
                 "teaching_zone":serial(self.teaching_zone), "seating_zone":serial(self.seating_zone),
                 "teacher_desk":serial(self.teacher_desk),
                 "board_area":serial(self.board_area),
                 "student_seating_areas":[serial(p) for p in self.student_seating_areas],
                 "movement_corridors":[serial(p) for p in self.movement_corridors],
                 "entry_exit_doorway":serial(self.entry_exit_doorway),
                 "classroom_boundary":serial(self.classroom_boundary),
                 "occlusion_areas":[serial(p) for p in self.occlusion_areas],
                 "ignore_regions":[serial(p) for p in self.ignore_regions],
                 "overlaps":[list(p) for p in self.overlaps],
                 "reference_signature":self.reference_signature}
        if self.entrance_exit_line:
            value["entrance_exit_line"] = {"start":list(self.entrance_exit_line.start),
                "end":list(self.entrance_exit_line.end),"positive_direction":self.entrance_exit_line.positive_direction}
        return value

    def usable(self, *, camera_id: str | None = None, today: date | None = None) -> tuple[bool, str]:
        if self.valid_until and date.fromisoformat(self.valid_until) < (today or date.today()):
            return False, "calibration_stale"
        if camera_id and self.camera_id and camera_id != self.camera_id:
            return False, "calibration_camera_mismatch"
        if self.camera_id and not camera_id:
            return False, "calibration_camera_id_required"
        return True, "spatial_evidence_available"

    @staticmethod
    def contains(polygon: Polygon | None, point: Point) -> bool:
        if polygon is None: return False
        x,y = point
        inside = False
        j = len(polygon)-1
        for i,(xi,yi) in enumerate(polygon):
            xj,yj = polygon[j]
            cross = _orientation((xj,yj),(xi,yi),(x,y))
            if abs(cross) < 1e-10 and min(xi,xj)-1e-10 <= x <= max(xi,xj)+1e-10 and min(yi,yj)-1e-10 <= y <= max(yi,yj)+1e-10:
                return True
            if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi)+xi: inside = not inside
            j=i
        return inside

    def in_teaching_zone(self, point: Point) -> bool: return self.contains(self.teaching_zone,point)
    def in_board_area(self, point: Point) -> bool: return self.contains(self.board_area,point)
    def in_teacher_desk(self, point: Point) -> bool: return self.contains(self.teacher_desk,point)
    def in_ignore_region(self, point: Point) -> bool: return any(self.contains(p,point) for p in self.ignore_regions)
    def in_seating_zone(self, point: Point) -> bool:
        return self.contains(self.seating_zone,point) or any(self.contains(p,point) for p in self.student_seating_areas)

    def teaching_crop_region(self) -> tuple[float, float, float, float] | None:
        """Normalized [x1, y1, x2, y2] bounding box covering teaching/board/desk zones."""
        polys = [p for p in (self.teaching_zone, self.teacher_desk, self.board_area) if p]
        if not polys:
            return None
        xs = [pt[0] for poly in polys for pt in poly]
        ys = [pt[1] for poly in polys for pt in poly]
        return (max(0.0, min(xs) - 0.04), max(0.0, min(ys) - 0.04), min(1.0, max(xs) + 0.04), min(1.0, max(ys) + 0.04))

    @staticmethod
    def compute_frame_signature(image_bgr: Any) -> str | None:
        try:
            import cv2, numpy as np
            gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if len(image_bgr.shape) == 3 else image_bgr
            small = cv2.resize(gray, (16, 16), interpolation=cv2.INTER_AREA)
            norm = (small.astype(np.float32) / 255.0).flatten()
            return ",".join(f"{v:.3f}" for v in norm)
        except Exception:
            return None

    def detect_camera_shift(self, image_bgr: Any, threshold: float = 0.24) -> tuple[bool, float]:
        if not self.reference_signature:
            return False, 0.0
        curr = self.compute_frame_signature(image_bgr)
        if not curr:
            return False, 0.0
        try:
            a = [float(x) for x in self.reference_signature.split(",")]
            b = [float(x) for x in curr.split(",")]
            if len(a) != len(b) or not a:
                return False, 0.0
            mad = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
            return mad >= threshold, round(mad, 4)
        except Exception:
            return False, 0.0


class DoorwayObserver:
    """Confirm a finite-line crossing only after reliable samples dwell on its new side."""
    def __init__(self, line: DirectionalLine, margin: float = .012, dwell: float = 1,
                 max_gap: float = 2.5, doorway_region: Polygon | None = None):
        if margin <= 0 or dwell <= 0 or max_gap <= 0: raise ValueError("Doorway confirmation settings must be positive")
        self.line,self.margin,self.dwell,self.max_gap=line,margin,dwell,max_gap
        self.doorway_region=doorway_region
        self.anchor: Point | None=None; self.last: float | None=None; self.pending: tuple[str,float] | None=None
        self.state="unobserved"

    def update(self,timestamp:float,point:Point,*,continuity_reliable:bool=True)->tuple[str,float]|None:
        from math import dist
        gap_reset=False
        if len(point)!=2 or any(not math.isfinite(c) or not 0<=c<=1 for c in point):
            self.anchor=self.pending=None; self.state="invalid_position"; return None
        if self.last is not None:
            if timestamp<=self.last: self.state="out_of_order"; return None
            if timestamp-self.last>self.max_gap: self.anchor=self.pending=None; gap_reset=True; self.state="gap_reset"
        self.last=timestamp
        if not continuity_reliable:
            # Discard cross-fragment history, but seed this fragment so later
            # within-fragment motion can establish a fresh directional crossing.
            self.anchor,self.pending=point,None; self.state="uncertain_crossing"; return None
        side=abs(self.line.signed_side(point))
        if side<self.margin*dist(self.line.start,self.line.end):
            self.pending=None; self.state="near_doorway_line"; return None
        crossing=self.line.crossing(self.anchor,point) if self.anchor else None
        if crossing and self.doorway_region and self.anchor is not None:
            intersection=self.line.intersection(self.anchor,point)
            if intersection is None or not CameraCalibration.contains(self.doorway_region,intersection):
                crossing=None
        if crossing is None:
            self.anchor,self.pending=point,None
            self.state="gap_reset" if gap_reset else "approaching_doorway" if side < .08 else "near_doorway"
        elif self.pending is None or self.pending[0]!=crossing:
            self.pending=(crossing,timestamp); self.state="crossing_pending_dwell"
        elif timestamp-self.pending[1]>=self.dwell:
            event=self.pending; self.anchor,self.pending=point,None; self.state=f"confirmed_{crossing}_crossing"
            return event
        else: self.state="crossing_pending_dwell"
        return None

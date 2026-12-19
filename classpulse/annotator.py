"""Continuous VisionTrack-style annotated MP4 generator for authorized recordings.

Renders calibrated zones, color-coded teacher/candidate/person boxes, anonymous
track trails, HUD status (raw YES/NO, highest box %, role state, punctuality,
presence ratio), and timeline progress bar using actual source video timestamps.
Never extrapolates bounding boxes across camera gaps or no-data intervals.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import subprocess
from typing import Any, Iterable, Sequence

import cv2
import numpy as np

from .calibration import CameraCalibration


def _official_band_bgr(confidence: float | None) -> tuple[int, int, int]:
    if confidence is None:
        return (166, 148, 138)
    from .core.config import teacher_tier
    tier = teacher_tier(confidence)
    return tier["bgr"] if tier else (57, 40, 214)


@dataclass(frozen=True)
class AnnotationConfig:
    show_zones: bool = True
    show_trails: bool = True
    show_person_boxes: bool = True
    trail_length: int = 18
    staleness_horizon_seconds: float = 0.75
    codec: str = "libx264"


@dataclass
class FrameAnnotationState:
    timestamp: float
    raw_present: str = "N/A"
    highest_confidence: float | None = None
    confidence_color: str = "N/A"
    camera_health: str = "no_data"
    role_confirmed: bool = False
    confirmed_track_id: str | None = None
    start_status: str = "Awaiting teacher"
    end_status: str = "In progress"
    presence_ratio: float = 0.0
    criterion: str = "PENDING / UNCERTAIN"
    detections: list[dict[str, Any]] = field(default_factory=list)
    person_boxes: list[tuple[float, float, float, float]] = field(default_factory=list)
    intervals: list[dict[str, Any]] = field(default_factory=list)
    duration: float = 1800.0
    sampled: bool = True
    observation: dict[str, Any] | None = None


class _H264PipeWriter:
    def __init__(self, path: Path, width: int, height: int, fps: float) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.width = int(width)
        self.height = int(height)
        self.fps = float(fps)
        self._proc = None
        self._cv_writer = None
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{self.width}x{self.height}", "-r", f"{self.fps:.6f}", "-i", "-",
            "-an", "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(self.path),
        ]
        try:
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self._proc = None
            for fourcc in ("avc1", "mp4v"):
                w = cv2.VideoWriter(str(self.path), cv2.VideoWriter.fourcc(*fourcc), self.fps, (self.width, self.height))
                if w.isOpened():
                    self._cv_writer = w
                    break
                w.release()
            if self._cv_writer is None:
                raise RuntimeError(f"Unable to open H.264/MP4 writer for {self.path}")

    def write(self, frame_bgr: np.ndarray) -> None:
        if self._proc is not None:
            assert self._proc.stdin is not None
            self._proc.stdin.write(frame_bgr.tobytes())
        elif self._cv_writer is not None:
            self._cv_writer.write(frame_bgr)

    def close(self) -> None:
        if self._proc is not None:
            if self._proc.stdin is not None:
                self._proc.stdin.close()
            ret = self._proc.wait()
            if ret != 0:
                raise RuntimeError(f"ffmpeg exited with status {ret}")
        if self._cv_writer is not None:
            self._cv_writer.release()


class ClassroomVideoAnnotator:
    """Render continuous VisionTrack-style classroom monitoring frames."""

    def __init__(
        self,
        *,
        geometry: CameraCalibration | None = None,
        config: AnnotationConfig | None = None,
        title: str = "ClassPulse Hybrid CV",
    ) -> None:
        self.geometry = geometry
        self.config = config or AnnotationConfig()
        self.title = title
        self._trails: dict[str, deque[tuple[int, int]]] = {}

    def clear_trails(self) -> None:
        self._trails.clear()

    def render_frame(
        self,
        frame_bgr: np.ndarray,
        state: FrameAnnotationState,
        *,
        frame_timestamp: float,
    ) -> np.ndarray:
        canvas = frame_bgr.copy()
        h, w = canvas.shape[:2]

        # 1. Subtle calibrated polygons & doorway line
        if self.config.show_zones and self.geometry is not None:
            self._draw_zones(canvas, w, h)

        # 2. Check freshness / no_data boundary: never show stale boxes across gaps!
        age = abs(float(frame_timestamp) - float(state.timestamp))
        fresh = (
            state.camera_health != "no_data"
            and state.raw_present != "N/A"
            and age <= self.config.staleness_horizon_seconds
        )
        if not fresh:
            self.clear_trails()
        else:
            # 3. Associated person boxes (Phase 6 blue for other detected person)
            if self.config.show_person_boxes:
                for pb in state.person_boxes:
                    px1, py1, px2, py2 = pb
                    if max(px2, py2) <= 1.05:
                        px1, py1, px2, py2 = px1 * w, py1 * h, px2 * w, py2 * h
                    cv2.rectangle(canvas, (int(px1), int(py1)), (int(px2), int(py2)), (210, 130, 40), 1)

            # 4. Teacher candidates & confirmed role track (primary/secondary hierarchy)
            from .core.config import SECONDARY_BGR
            from .progressive import confidence_bgr, partition_detections
            box_font = max(0.36, min(0.52, w / 1000.0))
            primary_det, secondary_dets = partition_detections(state.detections, observation=state.observation)
            ordered = [(primary_det, True)] if primary_det else []
            for det, is_primary in ordered:
                box = det.get("box_xyxy") or det.get("bbox")
                if not box or len(box) != 4:
                    continue
                bx1, by1, bx2, by2 = (float(v) for v in box)
                if max(bx2, by2) <= 1.05:
                    bx1, by1, bx2, by2 = bx1 * w, by1 * h, bx2 * w, by2 * h
                x1, y1, x2, y2 = int(round(bx1)), int(round(by1)), int(round(bx2)), int(round(by2))
                conf = det.get("confidence")
                pct = det.get("confidence_percent")
                if pct is None and conf is not None:
                    pct = float(conf) * 100.0
                tid = str(det.get("track_id") or "cand")
                is_role = bool(det.get("role_confirmed"))
                is_verified = bool(det.get("reviewed_role"))
                color = (confidence_bgr(float(pct)) if pct is not None else (165, 105, 25)) if is_primary else SECONDARY_BGR
                if is_primary:
                    thickness = 4 if (is_role or is_verified) else 3
                    if is_role or is_verified:
                        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thickness)
                    else:
                        # Dashed outline for uncertain primary candidate
                        for p1, p2 in [((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))]:
                            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                            dist = max(1, int(math.hypot(dx, dy)))
                            for d in range(0, dist, 14):
                                t0, t1 = d / dist, min(1.0, (d + 8) / dist)
                                cv2.line(canvas, (int(p1[0] + dx * t0), int(p1[1] + dy * t0)), (int(p1[0] + dx * t1), int(p1[1] + dy * t1)), color, thickness)
                else:
                    cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 1)

                if is_primary and self.config.show_trails and tid:
                    cx, cy = (x1 + x2) // 2, y2
                    trail = self._trails.setdefault(tid, deque(maxlen=self.config.trail_length))
                    trail.append((cx, cy))
                    pts = list(trail)
                    for idx in range(1, len(pts)):
                        cv2.line(canvas, pts[idx - 1], pts[idx], color, 2, cv2.LINE_AA)

                if is_primary:
                    pct_str = f"{pct:.1f}%" if pct is not None else "N/A"
                    label = "Teacher (tracking)" if det.get("tracking_supported") else f"Teacher {pct_str}"
                    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, box_font, 1)
                    hud_h = 44 if w < 640 else 52
                    ly = max(hud_h + th + 10, y1)
                    cv2.rectangle(canvas, (x1, ly - th - 8), (x1 + tw + 10, ly), color, -1)
                    text_color = (22, 27, 14) if (pct is not None and 70.0 <= pct < 90.0) else (255, 255, 255)
                    cv2.putText(canvas, label, (x1 + 5, ly - 5), cv2.FONT_HERSHEY_SIMPLEX, box_font, text_color, 1, cv2.LINE_AA)
                else:
                    cv2.putText(canvas, "Secondary person", (x1, max(16, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, box_font * 0.85, color, 1, cv2.LINE_AA)

        # 5. Top translucent graphite HUD
        self._draw_hud(canvas, state, frame_timestamp=frame_timestamp, fresh=fresh)

        # 6. Bottom timeline strip
        self._draw_timeline(canvas, state, frame_timestamp=frame_timestamp)
        return canvas

    def _draw_zones(self, canvas: np.ndarray, w: int, h: int) -> None:
        geometry = self.geometry
        if geometry is None:
            return
        overlay = canvas.copy()
        zone_specs = [
            ("teaching_zone", geometry.teaching_zone, (112, 122, 11), "TEACHING ZONE"),
            ("teacher_desk", getattr(geometry, "teacher_desk", None), (200, 140, 20), "TEACHER DESK"),
            ("board_area", getattr(geometry, "board_area", None), (60, 175, 110), "BOARD AREA"),
            ("seating_zone", geometry.seating_zone, (150, 125, 95), "SEATING ZONE"),
            ("entry_exit_doorway", geometry.entry_exit_doorway, (0, 165, 225), "DOORWAY"),
        ]
        for _name, poly, color, label in zone_specs:
            if not poly:
                continue
            pts = np.array([[int(x * w), int(y * h)] for x, y in poly], dtype=np.int32)
            cv2.fillPoly(overlay, [pts], color)
            cv2.polylines(canvas, [pts], True, color, 1, cv2.LINE_AA)
            cv2.putText(canvas, label, (int(pts[0][0]) + 4, max(44, int(pts[0][1]) + 16)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
        cv2.addWeighted(overlay, 0.14, canvas, 0.86, 0, canvas)
        if geometry.entrance_exit_line is not None:
            p1 = (int(geometry.entrance_exit_line.start[0] * w), int(geometry.entrance_exit_line.start[1] * h))
            p2 = (int(geometry.entrance_exit_line.end[0] * w), int(geometry.entrance_exit_line.end[1] * h))
            cv2.line(canvas, p1, p2, (0, 200, 255), 2, cv2.LINE_AA)

    def _draw_hud(self, canvas: np.ndarray, state: FrameAnnotationState, *, frame_timestamp: float, fresh: bool) -> None:
        h, w = canvas.shape[:2]
        bar_h = 44 if w < 640 else 52
        overlay = canvas.copy()
        cv2.rectangle(overlay, (0, 0), (w, bar_h), (20, 28, 32), -1)
        cv2.addWeighted(overlay, 0.82, canvas, 0.18, 0, canvas)

        mins = int(frame_timestamp // 60)
        secs = frame_timestamp % 60
        conf_txt = f"{state.highest_confidence * 100:.1f}%" if state.highest_confidence is not None else "N/A"
        top_left = f"{self.title} | {mins:02d}:{secs:05.2f} | RAW:{state.raw_present} {conf_txt}"
        role_txt = f"ROLE:{state.confirmed_track_id} [CONFIRMED]" if state.role_confirmed and state.confirmed_track_id else "ROLE:Unconfirmed"
        pct_txt = f"{state.start_status} | Pres:{state.presence_ratio * 100:.0f}%"

        hud_f1 = max(0.31, min(0.48, w / 1250.0))
        hud_f2 = max(0.29, min(0.44, w / 1350.0))
        cv2.putText(canvas, top_left, (10, 18 if w < 640 else 20), cv2.FONT_HERSHEY_SIMPLEX, hud_f1, (235, 242, 246), 1, cv2.LINE_AA)
        cv2.putText(canvas, f"{role_txt} | {pct_txt}", (10, 36 if w < 640 else 42), cv2.FONT_HERSHEY_SIMPLEX, hud_f2, (176, 206, 202), 1, cv2.LINE_AA)

        if not fresh or state.camera_health == "no_data":
            cv2.rectangle(canvas, (12, bar_h + 8), (330, bar_h + 34), (24, 35, 180), -1)
            cv2.putText(canvas, "NO CURRENT SAMPLE / CAMERA NO DATA", (18, bar_h + 26),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)

    @staticmethod
    def _draw_timeline(canvas: np.ndarray, state: FrameAnnotationState, *, frame_timestamp: float) -> None:
        h, w = canvas.shape[:2]
        y1, y2 = h - 10, h
        cv2.rectangle(canvas, (0, y1), (w, y2), (24, 34, 40), -1)
        dur = max(1e-3, float(state.duration))
        colors = {
            "present": (120, 138, 11),
            "inferred": (168, 152, 90),
            "absent": (54, 130, 217),
            "unknown": (160, 150, 140),
            "no_data": (68, 60, 56),
        }
        for seg in state.intervals:
            x_start = int(max(0, min(w, (float(seg["start"]) / dur) * w)))
            x_end = int(max(x_start + 1, min(w, (float(seg["end"]) / dur) * w)))
            cv2.rectangle(canvas, (x_start, y1), (x_end, y2), colors.get(seg["state"], (140, 140, 140)), -1)
        cursor_x = int(max(0, min(w - 2, (frame_timestamp / dur) * w)))
        cv2.rectangle(canvas, (cursor_x, y1 - 2), (cursor_x + 2, y2), (255, 255, 255), -1)


def annotate_video_from_states(
    input_video: Path,
    output_video: Path,
    states: Sequence[FrameAnnotationState],
    *,
    geometry: CameraCalibration | None = None,
    title: str = "ClassPulse Hybrid CV",
    max_seconds: float | None = None,
) -> dict[str, Any]:
    """Render a continuous annotated H.264 MP4 from timestamped session states."""
    cap = cv2.VideoCapture(str(input_video), cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open input video: {input_video}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = 10.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise RuntimeError("Invalid video frame dimensions")
        ordered = sorted(states, key=lambda s: s.timestamp)
        annotator = ClassroomVideoAnnotator(geometry=geometry, title=title)
        writer = _H264PipeWriter(output_video, width, height, fps)
        idx = 0
        s_idx = 0
        frames_written = 0
        try:
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break
                pts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
                if not math.isfinite(pts) or pts < 0:
                    pts = idx / fps
                if max_seconds is not None and pts > max_seconds:
                    break
                while s_idx + 1 < len(ordered) and ordered[s_idx + 1].timestamp <= pts + 1e-7:
                    s_idx += 1
                state = ordered[s_idx] if ordered else FrameAnnotationState(timestamp=pts)
                if state.observation:
                    period = state.observation["sample_period_seconds"] or 0
                    if pts < state.timestamp - 1e-7 or pts - state.timestamp > period + min(.05, .15 * period):
                        state = FrameAnnotationState(timestamp=pts, duration=state.duration, sampled=False)
                rendered = annotator.render_frame(bgr, state, frame_timestamp=pts)
                writer.write(rendered)
                frames_written += 1
                idx += 1
        finally:
            writer.close()
    finally:
        cap.release()
    with output_video.open("rb") as rendered_video:
        digest = hashlib.file_digest(rendered_video, "sha256").hexdigest()
    return {
        "output_video": str(output_video),
        "frames_written": frames_written,
        "width": width,
        "height": height,
        "fps": fps,
        "sha256": digest,
    }


def render_authorized_recording(
    *,
    root: Path,
    recording_id: str,
    occurrence_id: str | None = None,
    output_video: Path,
    summary_json: Path | None = None,
    states_json: Path | None = None,
    calibration_path: Path | None = None,
    max_seconds: float | None = None,
) -> dict[str, Any]:
    """Export a continuous VisionTrack-style annotated MP4 for an authorized recording."""
    from .occurrences import get_occurrence, recording_window
    from .recordings import RecordingCatalog

    catalog = RecordingCatalog(root)
    geometry = CameraCalibration.from_file(calibration_path) if calibration_path else None
    title = f"ClassPulse Hybrid CV | {recording_id}"
    duration_override: float | None = None
    if occurrence_id:
        occurrence = get_occurrence(root, occurrence_id)
        duration_override, _ = recording_window(occurrence, recording_id)
        title = f"{occurrence.get('course', 'Lecture')} | {recording_id}"

    with catalog.analysis(recording_id) as source:
        source.check_access()
        dur = float(duration_override or source.duration or 1800.0)
        states: list[FrameAnnotationState] = []
        if states_json is not None:
            raw_states = json.loads(states_json.read_text(encoding="utf-8"))
            for item in raw_states:
                states.append(FrameAnnotationState(duration=dur, **item))
        else:
            states = [FrameAnnotationState(timestamp=0.0, duration=dur, camera_health="healthy", sampled=True)]
        result = annotate_video_from_states(
            Path(source.decoder_path),
            output_video,
            states,
            geometry=geometry,
            title=title,
            max_seconds=max_seconds,
        )
        source.check_access()

    payload = {
        "recording_id": recording_id,
        "occurrence_id": occurrence_id,
        "states_count": len(states),
        **result,
    }
    if summary_json is not None:
        summary_json.parent.mkdir(parents=True, exist_ok=True)
        summary_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--recording-id", required=True)
    parser.add_argument("--occurrence-id", default=None)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary-json", type=Path, default=None)
    parser.add_argument("--states-json", type=Path, default=None)
    parser.add_argument("--calibration", type=Path, default=None)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args(argv)
    summary_path = args.summary_json or args.output.with_suffix(".json")
    result = render_authorized_recording(
        root=args.root,
        recording_id=args.recording_id,
        occurrence_id=args.occurrence_id,
        output_video=args.output,
        summary_json=summary_path,
        states_json=args.states_json,
        calibration_path=args.calibration,
        max_seconds=args.max_seconds,
    )
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

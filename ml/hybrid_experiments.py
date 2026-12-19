"""Experiment A-F structured ablation & evaluation harness for Hybrid ClassPulse 2.0.

Compares without retraining or model downloads:
- Experiment A: Teacher detector only
- Experiment B: Teacher detector + pretrained YOLO11n person detection
- Experiment C: Models + real ByteTrack tracking
- Experiment D: Models + tracking + spatial calibration rules
- Experiment E: Models + tracking + spatial & temporal evidence aggregation
- Experiment F: Experiment E + optional posture/gesture estimation
"""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Sequence
import json
from pathlib import Path
from typing import Any

from classpulse.calibration import CameraCalibration
from classpulse.evaluation import evaluate
from classpulse.fusion import Fusion
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.posture import PostureEstimator
from classpulse.tracking import Box, Detection, TrackManager, TrackingConfig, UltralyticsByteTrackAdapter, deduplicate_detections, intersection_over_union


def _prediction_box(values: Sequence[float]) -> Box:
    left, top, right, bottom = values
    return float(left), float(top), float(right), float(bottom)


def _iou_track_id_switches(prev_map: list[tuple[tuple[float, float, float, float], str]],
                           curr_map: list[tuple[tuple[float, float, float, float], str]]) -> int:
    switches = 0
    for c_box, c_tid in curr_map:
        best_iou, best_prev = max(((intersection_over_union(c_box, p_box), p_tid) for p_box, p_tid in prev_map), default=(0.0, None))
        if best_prev is not None and best_iou >= 0.4 and best_prev != c_tid:
            switches += 1
    return switches


def run_experiment(
    data: dict[str, Any],
    *,
    experiment: str,
    threshold: float = 0.449,
    nms_iou: float = 0.70,
    geometry: CameraCalibration | None = None,
    person_threshold: float = 0.25,
    temporal_window: float = 8.0,
    occlusion_seconds: float = 2.0,
    role_threshold: float = 0.55,
    minimum_dwell_seconds: float = 0.0,
) -> dict[str, Any]:
    """Run one named experiment (A..F) on annotated frames without fabricating scores."""
    exp = experiment.upper()
    if exp not in {"A", "B", "C", "D", "E", "F", "G", "G2"}:
        raise ValueError("experiment must be A, B, C, D, E, F, G, or G2")

    use_person = exp in {"B", "C", "D", "E", "F", "G", "G2"}
    use_bytetrack = exp in {"C", "D", "E", "F", "G", "G2"}
    use_spatial = exp in {"D", "E", "F", "G", "G2"} and geometry is not None
    use_temporal = exp in {"E", "F", "G", "G2"}
    use_posture = exp == "F"
    use_adaptive = exp in {"G", "G2"}
    use_g2 = exp == "G2"

    release_threshold = 0.22 if use_adaptive else threshold
    bt_adapter = UltralyticsByteTrackAdapter(
        track_high_thresh=threshold,
        track_low_thresh=0.10,
        new_track_thresh=max(0.25, threshold - 0.15),
    ) if use_bytetrack else None
    tracker = TrackManager(config=TrackingConfig(
        association_iou=0.35,
        high_confidence_threshold=release_threshold,
        occlusion_tolerance_seconds=3.0 if use_adaptive else occlusion_seconds,
    ))
    role_cfg = RoleIntelligenceConfig(
        mode="adaptive_v2" if use_g2 else ("temporal_spatial" if (use_temporal and use_spatial) else "temporal" if use_temporal else "baseline"),
        window_seconds=6.0 if use_adaptive else temporal_window,
        minimum_confidence=0.45 if use_adaptive else max(0.10, role_threshold - 0.12),
        confirmation_observations=2 if use_temporal else 3,
        freshness_seconds=3.0 if use_g2 else 2.0,
        release_score=0.22 if use_g2 else 0.35,
        role_continuity_hold_seconds=3.0 if use_g2 else 2.5,
        retention_confidence_floor=0.22,
    )
    intel = TeacherIntelligence(config=role_cfg)
    posture = PostureEstimator() if use_posture else None
    zone_dwell: dict[str, float] = {}
    confirmed_tid: str | None = None
    last_confirmed_box: tuple[float, float, float, float] | None = None
    last_confirmed_ts: float | None = None

    frames_out: list[dict[str, Any]] = []
    condition_rows: dict[str, list[dict[str, Any]]] = {}
    false_confirmations = 0
    unresolved = 0
    unique_tracks: set[str] = set()
    id_switches = 0
    prev_track_boxes: list[tuple[tuple[float, float, float, float], str]] = []
    first_confirmed_ts: float | None = None
    present_seconds = 0.0
    frames = data.get("frames") or []

    for idx, frame in enumerate(frames):
        ts = float(frame.get("timestamp", idx * 0.5))
        dt = float(frames[idx + 1].get("timestamp", ts + 0.5) - ts) if idx + 1 < len(frames) else 0.5
        w = int(frame.get("width", 640))
        h = int(frame.get("height", 480))
        t_preds = list(frame.get("teacher_predictions") or [])
        p_preds = [
            p for p in (frame.get("person_predictions") or [])
            if float(p.get("confidence", 0.0)) >= person_threshold
        ] if use_person else []
        gt_present = bool(frame.get("teacher_boxes"))

        # Filter teacher predictions above candidate floor (0.10 when tracking, threshold when A/B raw)
        floor = 0.10 if use_bytetrack else threshold
        eligible = [p for p in t_preds if float(p["confidence"]) >= floor]

        # Person corroboration check when Experiment B+
        dets: list[Detection] = []
        for p in eligible:
            box = _prediction_box(p["box"])
            conf = float(p["confidence"])
            corroborated = True
            if use_person and p_preds:
                corroborated = any(intersection_over_union(box, _prediction_box(pb["box"])) >= 0.3 for pb in p_preds)
            role_eligible = conf >= threshold and (corroborated or not p_preds)
            dets.append(Detection(ts, box, conf, role="teacher_candidate", role_eligible=role_eligible))

        if bt_adapter is not None:
            dets = deduplicate_detections(dets, iou_threshold=0.45)
            # Adaptive Experiment G: bounded person-corroborated occlusion recovery for an already-confirmed teacher
            if (
                use_adaptive
                and not dets
                and confirmed_tid is not None
                and last_confirmed_box is not None
                and last_confirmed_ts is not None
                and (ts - last_confirmed_ts) <= 2.0
                and p_preds
            ):
                best_p = max(
                    ((intersection_over_union(last_confirmed_box, _prediction_box(pb["box"])), pb) for pb in p_preds),
                    key=lambda x: x[0],
                    default=(0.0, None),
                )
                if best_p[0] >= 0.30 and best_p[1] is not None:
                    pbox = _prediction_box(best_p[1]["box"])
                    dets = [Detection(ts, pbox, 0.55, role="teacher_candidate", role_eligible=True)]
            dets = bt_adapter.update(dets)

        if exp == "A" or exp == "B":
            # Raw detector / detector+person baseline without ByteTrack/spatial/temporal rules
            decision: bool | None = any(d.role_eligible for d in dets)
            if not eligible and not gt_present:
                decision = False
            elif any(not d.role_eligible and d.confidence >= 0.10 for d in dets) and not decision:
                decision = None
            selected_tid = None
        else:
            tracked = tracker.update(dets, timestamp=ts)
            curr_tb = [(tr.observations[-1].box, tr.track_id) for tr in tracked]
            id_switches += _iou_track_id_switches(prev_track_boxes, curr_tb)
            prev_track_boxes = curr_tb
            unique_tracks.update(tr.track_id for tr in tracked)

            ev_list: list[CandidateEvidence] = []
            tz_scores = sorted(
                [
                    tr.observations[-1].confidence
                    for tr in tracked
                    if use_spatial and geometry and geometry.in_teaching_zone(
                        ((tr.observations[-1].box[0] + tr.observations[-1].box[2]) / (2.0 * max(1, w)), tr.observations[-1].box[3] / max(1, h))
                    )
                ],
                reverse=True,
            )
            tz_ambiguous = len(tz_scores) > 1 and (tz_scores[0] - tz_scores[1]) < 0.10
            for tr in tracked:
                obs = tr.observations[-1]
                x1, y1, x2, y2 = obs.box
                foot = ((x1 + x2) / (2.0 * max(1, w)), y2 / max(1, h))
                in_tz = bool(use_spatial and geometry and geometry.in_teaching_zone(foot))
                in_sz = bool(use_spatial and geometry and geometry.in_seating_zone(foot))
                if in_tz:
                    zone_dwell[tr.track_id] = zone_dwell.get(tr.track_id, 0.0) + max(0.0, dt)
                dwell_ok = zone_dwell.get(tr.track_id, 0.0) >= minimum_dwell_seconds
                p_hint = 0.0
                p_label = "unknown"
                if posture is not None:
                    est = posture.estimate(tr.track_id, ts, obs.box, w, h)
                    p_hint = est.posture_hint
                    p_label = est.posture_label
                is_confirmed_track = bool(use_adaptive and confirmed_tid is not None and tr.track_id == confirmed_tid)
                effective_in_tz = in_tz or is_confirmed_track
                ev_list.append(
                    CandidateEvidence(
                        track_id=tr.track_id,
                        timestamp=ts,
                        detector_confidence=obs.confidence,
                        teaching_zone=effective_in_tz,
                        at_front_of_room=in_tz and not in_sz,
                        role_hint=0.5 if use_person else 0.0,
                        spatial_hint=1.0 if (effective_in_tz and dwell_ok) else 0.0,
                        posture_hint=p_hint,
                        posture_label=p_label,
                        dwell_seconds=zone_dwell.get(tr.track_id, 0.0),
                        contradictory=bool(use_spatial and in_sz and not in_tz and not is_confirmed_track),
                        competing=tz_ambiguous if use_spatial else (len(tracked) > 1),
                        previously_confirmed=is_confirmed_track,
                    )
                )
            role_res = intel.update(ts, ev_list)
            selected_tid = role_res.track_id
            if role_res.status == "teacher_selected" and selected_tid is not None:
                decision = True
                confirmed_tid = selected_tid
                sel_tr = next((tr for tr in tracked if tr.track_id == selected_tid), None)
                if sel_tr is not None:
                    last_confirmed_box = sel_tr.observations[-1].box
                    last_confirmed_ts = ts
                if first_confirmed_ts is None:
                    first_confirmed_ts = ts
            elif role_res.status in {"unknown_no_candidate", "role_evidence_expired"} and not dets:
                decision = False
            elif use_spatial and ev_list and not any(ev.teaching_zone for ev in ev_list):
                # Reliably teacher-absent: zero candidates inside calibrated teaching_zone
                decision = False
            else:
                decision = None

        if decision is True and not gt_present:
            false_confirmations += 1
        elif decision is None:
            unresolved += 1
        if decision is True:
            present_seconds += max(0.0, dt)

        eval_row = {
            "teacher_boxes": frame.get("teacher_boxes") or [],
            "teacher_predictions": t_preds,
            "teacher_present": decision,
        }
        frames_out.append(eval_row)
        for tag in frame.get("conditions") or []:
            condition_rows.setdefault(str(tag), []).append(eval_row)

    metrics = evaluate(frames_out, threshold=threshold, nms=nms_iou)
    truth = data.get("lecture_truth") or {}
    arrival_err = (
        abs(first_confirmed_ts - float(truth["arrival_seconds"]))
        if (first_confirmed_ts is not None and truth.get("arrival_seconds") is not None)
        else None
    )
    presence_err = (
        abs(present_seconds - float(truth["present_seconds"]))
        if truth.get("present_seconds") is not None
        else None
    )
    return {
        "experiment": exp,
        "split": data.get("split", "unspecified"),
        "detection": metrics["detections"],
        "selective_accuracy": metrics["selective_accuracy"],
        "decision_coverage": metrics["decision_coverage"],
        "correct_over_all_frames": metrics["correct_over_all_frames"],
        "false_teacher_confirmations": false_confirmations,
        "unresolved_cases": unresolved,
        "tracking": {
            "unique_tracks": len(unique_tracks),
            "id_switches": id_switches,
        },
        "lecture_errors": {
            "arrival_time_error_seconds": arrival_err,
            "presence_duration_error_seconds": presence_err,
        },
        "conditions": {tag: evaluate(rows, threshold=threshold, nms=nms_iou)["selective_accuracy"] for tag, rows in condition_rows.items()},
    }


def run_all_experiments(data: dict[str, Any], *, geometry: CameraCalibration | None = None, **kwargs: Any) -> dict[str, Any]:
    return {
        "split": data.get("split", "unspecified"),
        "total_frames": len(data.get("frames") or []),
        "experiments": {
            exp: run_experiment(data, experiment=exp, geometry=geometry, **kwargs)
            for exp in ("A", "B", "C", "D", "E", "F")
        },
    }


def cache_video_predictions(
    video_path: Path,
    *,
    cache_dir: Path,
    teacher_weights: Path,
    person_weights: Path,
    resolution: int = 640,
    analysis_fps: float = 2.0,
    device: str = "mps",
    candidate_floor: float = 0.10,
    nms_iou: float = 0.70,
    teacher_detector: Any | None = None,
    person_detector: Any | None = None,
) -> dict[str, Any]:
    """Run real E02 + YOLO11n inference on an MP4 and cache predictions by checksum."""
    import hashlib
    import math
    import resource
    from time import perf_counter
    import cv2
    from classpulse.detectors import Frame, LocalDetector, ModelSpec

    video_sha = hashlib.sha256(video_path.read_bytes()).hexdigest()
    teacher_sha = hashlib.sha256(teacher_weights.read_bytes()).hexdigest()
    person_sha = hashlib.sha256(person_weights.read_bytes()).hexdigest()
    key = hashlib.sha256(
        f"{video_sha}:{teacher_sha}:{person_sha}:{resolution}:{analysis_fps:.3f}:{candidate_floor:.3f}:{nms_iou:.3f}".encode()
    ).hexdigest()[:24]
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{video_path.stem}_{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    if teacher_detector is None:
        t_spec = ModelSpec("teacher_yolo11n_E02", "1.0", "ultralytics", teacher_weights, "teacher", teacher_sha, "detect")
        teacher_detector = LocalDetector(
            t_spec, threshold=candidate_floor, device=device,
            candidate_threshold=candidate_floor, resolution=resolution, nms_iou=nms_iou,
        )
    if person_detector is None:
        p_spec = ModelSpec("yolo11n_person", "1.0", "ultralytics", person_weights, "person", person_sha, "detect", class_id=0)
        person_detector = LocalDetector(
            p_spec, threshold=candidate_floor, device=device,
            candidate_threshold=candidate_floor, resolution=resolution, nms_iou=nms_iou,
        )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video for neural inference: {video_path}")
    sample_period = 1.0 / max(0.5, analysis_fps)
    next_ts = 0.0
    frame_id = 0
    frames_data: list[dict[str, Any]] = []
    t_latencies: list[float] = []
    p_latencies: list[float] = []
    t_wall0 = perf_counter()
    try:
        src_fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(src_fps) or src_fps <= 0:
            src_fps = 25.0
        idx = 0
        while True:
            ok, bgr = cap.read()
            if not ok or bgr is None:
                break
            pts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            if not math.isfinite(pts) or pts < 0:
                pts = idx / src_fps
            idx += 1
            if pts + 1e-6 < next_ts:
                continue
            next_ts = pts + sample_period
            h, w = bgr.shape[:2]
            frm = Frame(identifier=frame_id, timestamp=round(pts, 4), image=bgr, source_pts_seconds=round(pts, 4))
            t0 = perf_counter()
            t_preds = teacher_detector.predict(frm)
            t_latencies.append((perf_counter() - t0) * 1000.0)
            p0 = perf_counter()
            p_preds = person_detector.predict(frm)
            p_latencies.append((perf_counter() - p0) * 1000.0)
            frames_data.append({
                "frame_id": frame_id,
                "timestamp": round(pts, 4),
                "width": w,
                "height": h,
                "teacher_predictions": [{"box": list(pr.box), "confidence": round(pr.confidence, 4)} for pr in t_preds],
                "person_predictions": [{"box": list(pr.box), "confidence": round(pr.confidence, 4)} for pr in p_preds],
            })
            frame_id += 1
    finally:
        cap.release()

    wall_s = max(1e-6, perf_counter() - t_wall0)
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
    payload = {
        "video": video_path.name,
        "video_sha256": video_sha,
        "teacher_sha256": teacher_sha,
        "person_sha256": person_sha,
        "resolution": resolution,
        "analysis_fps": analysis_fps,
        "requested_device": device,
        "actual_device_teacher": getattr(teacher_detector, "actual_device", None),
        "actual_device_person": getattr(person_detector, "actual_device", None),
        "frames_sampled": len(frames_data),
        "wall_seconds": round(wall_s, 3),
        "effective_analysis_fps": round(len(frames_data) / wall_s, 3),
        "mean_teacher_ms": round(sum(t_latencies) / max(1, len(t_latencies)), 2),
        "mean_person_ms": round(sum(p_latencies) / max(1, len(p_latencies)), 2),
        "peak_rss_mb": round(rss_mb, 2),
        "frames": frames_data,
    }
    cache_file.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="Annotated dev/test JSON file")
    parser.add_argument("--calibration", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    data = json.loads(args.annotations.read_text())
    geom = CameraCalibration.from_dict(json.loads(args.calibration.read_text())) if args.calibration else None
    result = run_all_experiments(data, geometry=geom)
    payload = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n")
    print(payload)


if __name__ == "__main__":
    main()

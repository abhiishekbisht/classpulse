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
import json
from pathlib import Path
from typing import Any

from classpulse.calibration import CameraCalibration
from classpulse.evaluation import evaluate
from classpulse.fusion import Fusion
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence
from classpulse.posture import PostureEstimator
from classpulse.tracking import Detection, TrackManager, TrackingConfig, UltralyticsByteTrackAdapter, intersection_over_union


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
) -> dict[str, Any]:
    """Run one named experiment (A..F) on annotated frames without fabricating scores."""
    exp = experiment.upper()
    if exp not in {"A", "B", "C", "D", "E", "F"}:
        raise ValueError("experiment must be A, B, C, D, E, or F")

    use_person = exp in {"B", "C", "D", "E", "F"}
    use_bytetrack = exp in {"C", "D", "E", "F"}
    use_spatial = exp in {"D", "E", "F"} and geometry is not None
    use_temporal = exp in {"E", "F"}
    use_posture = exp == "F"

    bt_adapter = UltralyticsByteTrackAdapter(track_high_thresh=threshold, track_low_thresh=0.10) if use_bytetrack else None
    tracker = TrackManager(config=TrackingConfig(association_iou=0.35, high_confidence_threshold=threshold))
    role_cfg = RoleIntelligenceConfig(mode="temporal_spatial" if (use_temporal and use_spatial) else "temporal" if use_temporal else "baseline")
    intel = TeacherIntelligence(config=role_cfg)
    posture = PostureEstimator() if use_posture else None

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
        p_preds = list(frame.get("person_predictions") or []) if use_person else []
        gt_present = bool(frame.get("teacher_boxes"))

        # Filter teacher predictions above candidate floor (0.10 when tracking, threshold when A/B raw)
        floor = 0.10 if use_bytetrack else threshold
        eligible = [p for p in t_preds if float(p["confidence"]) >= floor]

        # Person corroboration check when Experiment B+
        dets: list[Detection] = []
        for p in eligible:
            box = tuple(float(v) for v in p["box"])
            conf = float(p["confidence"])
            corroborated = True
            if use_person and p_preds:
                corroborated = any(intersection_over_union(box, tuple(float(v) for v in pb["box"])) >= 0.3 for pb in p_preds)
            role_eligible = conf >= threshold and (corroborated or not p_preds)
            dets.append(Detection(ts, box, conf, role="teacher_candidate", role_eligible=role_eligible))

        if bt_adapter is not None:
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
            for tr in tracked:
                obs = tr.observations[-1]
                x1, y1, x2, y2 = obs.box
                foot = ((x1 + x2) / (2.0 * max(1, w)), y2 / max(1, h))
                in_tz = bool(use_spatial and geometry and geometry.in_teaching_zone(foot))
                in_sz = bool(use_spatial and geometry and geometry.in_seating_zone(foot))
                p_hint = 0.0
                p_label = "unknown"
                if posture is not None:
                    est = posture.estimate(tr.track_id, ts, obs.box, w, h)
                    p_hint = est.posture_hint
                    p_label = est.posture_label
                ev_list.append(
                    CandidateEvidence(
                        track_id=tr.track_id,
                        timestamp=ts,
                        detector_confidence=obs.confidence,
                        teaching_zone=in_tz,
                        at_front_of_room=in_tz and not in_sz,
                        role_hint=0.5 if use_person else 0.0,
                        spatial_hint=1.0 if in_tz else 0.0,
                        posture_hint=p_hint,
                        posture_label=p_label,
                        contradictory=bool(use_spatial and in_sz and not in_tz and obs.confidence < 0.70),
                        competing=len(tracked) > 1,
                    )
                )
            role_res = intel.update(ts, ev_list)
            selected_tid = role_res.track_id
            if role_res.status == "teacher_selected" and selected_tid is not None:
                decision = True
                if first_confirmed_ts is None:
                    first_confirmed_ts = ts
            elif role_res.status == "unknown_no_candidate" and not dets:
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


def run_all_experiments(data: dict[str, Any], *, geometry: CameraCalibration | None = None) -> dict[str, Any]:
    return {
        "split": data.get("split", "unspecified"),
        "total_frames": len(data.get("frames") or []),
        "experiments": {
            exp: run_experiment(data, experiment=exp, geometry=geometry)
            for exp in ("A", "B", "C", "D", "E", "F")
        },
    }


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

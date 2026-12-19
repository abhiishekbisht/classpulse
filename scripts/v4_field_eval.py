"""V4 controlled field-accuracy evaluator on human-reviewed frames with continuous video context."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import time
from typing import Literal
import cv2

from classpulse.detectors import Frame, LocalDetector, ModelSpec
from classpulse.fusion import Fusion
from classpulse.intelligence import RoleIntelligenceConfig
from classpulse.session import Session
from classpulse.tracking import TrackingConfig, UltralyticsByteTrackAdapter


def iou_xyxy(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    ua = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ub = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / max(1e-6, ua + ub - inter)


def evaluate_video_annotations(
    video_path: Path,
    annotation_path: Path,
    out_json: Path,
    *,
    target_fps: int = 5,
    device: str = "mps",
    max_duration_s: float | None = None,
    track_buffer_seconds: float = 2.5,
    role_overrides: dict | None = None,
    tracking_overrides: dict | None = None,
    experiment_id: str = "v3_baseline",
    halo_suppression_mode: Literal["off", "one_way", "symmetric", "evidence_guarded"] = "off",
) -> dict:
    root = Path(__file__).resolve().parents[1]
    ann = json.loads(annotation_path.read_text())
    reviewed = [f for f in (ann.get("frames") or []) if f.get("reviewed") is True]
    if not reviewed:
        raise ValueError(f"No human-reviewed frames in {annotation_path}")

    role_raw = dict(json.loads((root / "configs/role_intelligence_profiles.json").read_text())["profiles"]["hybrid_g3"])
    if role_overrides:
        role_raw.update(role_overrides)
    role_cfg = RoleIntelligenceConfig(**role_raw)

    track_raw = dict(json.loads((root / "configs/tracking_profiles.json").read_text())["profiles"]["baseline"])
    if tracking_overrides:
        track_raw.update(tracking_overrides)
    track_cfg = replace(TrackingConfig(**track_raw), allow_track_recovery=True)

    t_spec = ModelSpec.from_config(json.loads((root / "configs/selected-model.json").read_text()), root)
    p_spec = ModelSpec.from_config(json.loads((root / "configs/person_detector.json").read_text()), root)
    teacher_det = LocalDetector(t_spec, 0.449, candidate_threshold=0.10, device=device, resolution=640, nms_iou=0.50)
    person_det = LocalDetector(p_spec, 0.25, candidate_threshold=0.25, device=device, resolution=640, nms_iou=0.70)

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    vid_dur = total_frames / fps
    cap.release()

    max_ts = max(float(f["timestamp_s"]) for f in reviewed)
    run_dur = min(vid_dur, max_ts + 2.0) if max_duration_s is None else min(vid_dur, max_duration_s)
    stride = max(1, round(fps / float(target_fps)))
    period = stride / fps

    samples: list[dict] = []

    def on_frame(_frame: Frame, row: dict, _dur: float) -> None:
        obs = row.get("observation") or {}
        disp = obs.get("display") or {}
        box = disp.get("box") or obs.get("physical_box") or obs.get("teacher_box")
        t = float(obs.get("source_timestamp_seconds", row.get("source_video_seconds", 0.0)))
        candidates = [
            {
                key: detection.get(key)
                for key in (
                    "box_xyxy", "person_box", "teacher_box", "track_id",
                    "primary_teacher", "role_confirmed", "person_confidence",
                    "teacher_confidence", "tracking_association_score",
                )
            }
            for detection in row.get("detections", [])
        ]
        fusion_evidence = [
            {
                "state": evidence.state,
                "association_state": evidence.association_state,
                "score": evidence.score,
                "competing_teacher_count": evidence.competing_teacher_count,
                "teacher_box": list(evidence.teacher.box) if evidence.teacher else None,
                "teacher_confidence": evidence.teacher.confidence if evidence.teacher else None,
                "person_box": list(evidence.person.box) if evidence.person else None,
                "person_confidence": evidence.person.confidence if evidence.person else None,
            }
            for evidence in fusion.evidence
        ]
        raw_teacher_candidates = [
            {
                "box": list(candidate.box),
                "confidence": candidate.confidence,
                "label": candidate.label,
                "track_id": candidate.track_id,
            }
            for candidate in fusion.raw_teacher_candidates
        ]
        samples.append({
            "t": t,
            "state": obs.get("state") or row.get("observation_state") or "unknown",
            "box": box,
            "tid": obs.get("track_id"),
            "tc": obs.get("teacher_confidence"),
            "pc": obs.get("person_confidence"),
            "assoc": obs.get("association_score"),
            "reason": obs.get("support_reason") or (row.get("latest_role_decision") or {}).get("reason"),
            "raw_eligible": bool((obs.get("raw_neural") or {}).get("eligible")),
            "raw_conf": (obs.get("raw_neural") or {}).get("confidence"),
            "source_frame_index": row.get("source_frame_index"),
            "primary_teacher_track_id": row.get("primary_teacher_track_id"),
            "primary_teacher_state": row.get("primary_teacher_state"),
            "presence_basis": row.get("presence_basis"),
            "role_confirmed": row.get("role_confirmed"),
            "accumulated_role_evidence": obs.get("accumulated_role_evidence"),
            "primary_teacher_model_confidence": row.get("primary_teacher_model_confidence"),
            "continuity_diagnostic": row.get("continuity_diagnostic"),
            "candidates": candidates,
            "fusion_evidence": fusion_evidence,
            "raw_teacher_candidates": raw_teacher_candidates,
        })

    def frame_gen():
        c = cv2.VideoCapture(str(video_path))
        idx = 0
        while True:
            ok, img = c.read()
            if not ok:
                break
            ts = idx / fps
            if ts > run_dur:
                break
            if idx % stride == 0:
                yield Frame(idx, ts, img, source_pts_seconds=ts)
            idx += 1
        c.release()

    fusion = Fusion(
        teacher_det, person_det, cadence=1, nms=0.50, association=0.35,
        role_confirmation_confidence=0.449, resolution=640,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=halo_suppression_mode != "off",
        halo_suppression_mode="one_way" if halo_suppression_mode == "off" else halo_suppression_mode,
    )
    sess = Session(
        root / "private-data/runtime", run_dur, period, fusion,
        tracking=True, tracking_config=track_cfg, role_intelligence_config=role_cfg,
        role_profile_id="hybrid_g3", contextual_role=True, behavioral_diagnostics=True,
        persistence=False, on_frame=on_frame,
    )
    sess.metadata["diagnose_presence"] = True
    sess.backend_tracker = UltralyticsByteTrackAdapter(
        track_high_thresh=0.35, track_low_thresh=0.10, new_track_thresh=0.25,
        track_buffer_seconds=track_buffer_seconds, frame_rate=1.0 / period,
    )
    t0 = time.perf_counter()
    res = sess.run(frame_gen())
    wall_s = time.perf_counter() - t0

    tp = fp = tn = fn = unk_pos = unk_neg = 0
    box_iou_50 = 0
    box_ious: list[float] = []
    misses: list[dict] = []
    frame_results: list[dict] = []
    for f in reviewed:
        ts = float(f["timestamp_s"])
        gt_boxes = f.get("teacher_boxes") or []
        gt_pos = bool(gt_boxes)
        best = min(samples, key=lambda s: abs(s["t"] - ts))
        if abs(best["t"] - ts) > 0.35:
            continue
        pred = best["state"]
        gt_label = (
            "teacher_present" if gt_pos
            else "teacher_absent" if f.get("verified_absent") is True
            else "role_uncertain" if f.get("uncertain") is True
            else "unresolved_empty_annotation"
        )
        frame_result = {
            "id": f["id"],
            "timestamp_s": round(ts, 3),
            "ground_truth_label": gt_label,
            "ground_truth_boxes": gt_boxes,
            "sample_timestamp_s": round(best["t"], 3),
            "state": pred,
            "selected_track_id": best["tid"],
            "selected_box": best["box"],
            "support_reason": best["reason"],
            "teacher_confidence": best["tc"],
            "person_confidence": best["pc"],
            "association_score": best["assoc"],
            "primary_teacher_track_id": best["primary_teacher_track_id"],
            "primary_teacher_state": best["primary_teacher_state"],
            "presence_basis": best["presence_basis"],
            "role_confirmed": best["role_confirmed"],
            "accumulated_role_evidence": best["accumulated_role_evidence"],
            "continuity_diagnostic": best["continuity_diagnostic"],
            "raw_eligible": best["raw_eligible"],
            "raw_confidence": best["raw_conf"],
            "source_frame_index": best["source_frame_index"],
            "tracked_candidates": best["candidates"],
            "fusion_evidence": best["fusion_evidence"],
            "raw_teacher_candidates": best["raw_teacher_candidates"],
        }
        frame_results.append(frame_result)
        if pred in {"present", "inferred"}:
            if gt_pos:
                tp += 1
                best_iou = max((iou_xyxy(best["box"], b) for b in gt_boxes), default=0.0) if best["box"] else 0.0
                box_ious.append(best_iou)
                if best_iou >= 0.50:
                    box_iou_50 += 1
            else:
                fp += 1
        elif pred == "absent":
            if gt_pos:
                fn += 1
            else:
                tn += 1
        else:
            if gt_pos:
                unk_pos += 1
            else:
                unk_neg += 1
        if (gt_pos and pred not in {"present", "inferred"}) or (not gt_pos and pred in {"present", "inferred"}):
            misses.append({
                "id": f["id"],
                "ts": round(ts, 3),
                "sample_ts": round(best["t"], 3),
                "gt_pos": gt_pos,
                "gt_boxes": gt_boxes,
                "pred": pred,
                "pred_box": best["box"],
                "reason": best["reason"],
                "tc": round(best["tc"], 4) if best["tc"] is not None else None,
                "pc": round(best["pc"], 4) if best["pc"] is not None else None,
                "assoc": round(best["assoc"], 4) if best["assoc"] is not None else None,
                "tid": best["tid"],
                "source_frame_index": best["source_frame_index"],
                "primary_teacher_track_id": best["primary_teacher_track_id"],
                "primary_teacher_state": best["primary_teacher_state"],
                "presence_basis": best["presence_basis"],
                "role_confirmed": best["role_confirmed"],
                "continuity_diagnostic": best["continuity_diagnostic"],
                "candidates": best["candidates"],
                "fusion_evidence": best["fusion_evidence"],
                "raw_teacher_candidates": best["raw_teacher_candidates"],
                "raw_eligible": best["raw_eligible"],
                "raw_conf": round(best["raw_conf"], 4) if best["raw_conf"] is not None else None,
            })

    diagnostic_windows = []
    for frame_result in frame_results:
        if frame_result["ground_truth_label"] != "teacher_absent":
            continue
        ts = frame_result["timestamp_s"]
        window_start = max(0.0, ts - 45.0)
        diagnostic_windows.append({
            "annotation_id": frame_result["id"],
            "center_timestamp_s": ts,
            "window_start_s": window_start,
            "window_end_s": ts + 2.0,
            "samples": [
                sample for sample in samples
                if window_start <= sample["t"] <= ts + 2.0
            ],
        })

    pos_ts = [float(f["timestamp_s"]) for f in reviewed if f.get("teacher_boxes")]
    gt_first = min(pos_ts) if pos_ts else None
    pred_first_seen = res.get("first_teacher_observation")
    pred_confirmed = res.get("role_confirmed_at")

    decided = tp + fp + tn + fn
    prec = tp / max(1, tp + fp)
    rec_strict = tp / max(1, tp + fn + unk_pos)
    f1_strict = 2 * prec * rec_strict / max(1e-6, prec + rec_strict)

    out = {
        "experiment_id": experiment_id,
        "halo_suppression_mode": halo_suppression_mode,
        "video": video_path.name,
        "annotation_file": annotation_path.name,
        "target_fps": target_fps,
        "run_duration_s": round(run_dur, 2),
        "wall_s": round(wall_s, 2),
        "reviewed_frames": len(reviewed),
        "totals": res.get("totals"),
        "counts": {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "unknown_on_pos": unk_pos,
            "unknown_on_neg": unk_neg,
        },
        "decision_coverage": round(decided / max(1, len(reviewed)), 4),
        "selective_precision": round(prec, 4),
        "strict_recall_counting_unknown_as_miss": round(rec_strict, 4),
        "strict_f1": round(f1_strict, 4),
        "box_iou_50_on_tp": f"{box_iou_50}/{tp}",
        "mean_tp_iou": round(sum(box_ious) / max(1, len(box_ious)), 4),
        "reviewed_frame_results": frame_results,
        "negative_frame_diagnostic_windows": diagnostic_windows,
        "gt_first_teacher_s": gt_first,
        "pred_first_seen_s": pred_first_seen,
        "pred_confirmed_at_s": pred_confirmed,
        "arrival_error_first_seen_s": round(pred_first_seen - gt_first, 3) if (pred_first_seen is not None and gt_first is not None) else None,
        "arrival_error_confirmed_s": round(pred_confirmed - gt_first, 3) if (pred_confirmed is not None and gt_first is not None) else None,
        "mismatches_or_unknowns": misses,
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(out, indent=2))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, required=True)
    ap.add_argument("--ann", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fps", type=int, default=5)
    ap.add_argument("--device", default="mps")
    ap.add_argument("--max-duration-s", type=float)
    ap.add_argument("--experiment-id", default="v3_baseline")
    ap.add_argument(
        "--halo-suppression-mode",
        choices=("off", "one_way", "symmetric", "evidence_guarded"),
        default="off",
    )
    ap.add_argument("--track-buffer-seconds", type=float, default=2.5)
    args = ap.parse_args()
    res = evaluate_video_annotations(
        args.video,
        args.ann,
        args.out,
        target_fps=args.fps,
        device=args.device,
        max_duration_s=args.max_duration_s,
        track_buffer_seconds=args.track_buffer_seconds,
        experiment_id=args.experiment_id,
        halo_suppression_mode=args.halo_suppression_mode,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()

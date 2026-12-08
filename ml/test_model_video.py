"""Standalone E02 teacher-detector diagnostic runner on local video (no lecture reporting)."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import resource
import sys
from time import perf_counter

import cv2
import numpy as np

from classpulse.detectors import Frame, LocalDetector, ModelSpec
from classpulse.fusion import Fusion
from classpulse.registry import selected_teacher
from classpulse.timebase import SourceTimestamp, TimestampKind, TimestampNormalizer
from classpulse.tracking import TrackManager, TrackingConfig

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIDEO = ROOT / "private-data/recordings/Camera_05_Block_G_20261031140215_20261031170811_336020.mp4"
DEFAULT_CHECKPOINT = ROOT / "artifacts/models/trained/teacher_yolo11n_E02.pt"


def _band_color_bgr(confidence: float) -> tuple[tuple[int, int, int], str]:
    if confidence >= 0.90:
        return (66, 150, 20), "green"
    if confidence >= 0.70:
        return (0, 185, 225), "yellow"
    return (39, 39, 195), "red"


def _peak_rss_bytes() -> int:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(rss if sys.platform == "darwin" else rss * 1024)


def _estimate_stream_fps(video_path: Path, header_fps: float) -> float:
    """Measure true frame cadence from initial decoded PTS values when container FPS differs."""
    probe = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    if not probe.isOpened():
        return header_fps
    pts_list: list[float] = []
    try:
        for _ in range(45):
            ok, _ = probe.read()
            if not ok:
                break
            pos = probe.get(cv2.CAP_PROP_POS_MSEC)
            if math.isfinite(pos):
                pts_list.append(pos / 1000.0)
    finally:
        probe.release()
    if len(pts_list) >= 10:
        span = pts_list[-1] - pts_list[0]
        if span > 0:
            measured = (len(pts_list) - 1) / span
            if 1.0 <= measured <= 120.0:
                return round(measured, 3)
    return header_fps


def _open_writer(path: Path, fps: float, width: int, height: int):
    for fourcc_name in ("avc1", "mp4v"):
        writer = cv2.VideoWriter(
            str(path),
            cv2.VideoWriter_fourcc(*fourcc_name),
            fps,
            (width, height),
        )
        if writer.isOpened():
            return writer, fourcc_name
        writer.release()
    raise RuntimeError(f"Unable to open VideoWriter for {path}")


def _draw_sampled_overlay(
    canvas: np.ndarray,
    *,
    rel_s: float,
    pts_s: float,
    frame_idx: int,
    candidates: list[dict],
    device_label: str,
) -> np.ndarray:
    out = canvas.copy()
    h, w = out.shape[:2]
    for item in candidates:
        x1, y1, x2, y2 = [int(round(v)) for v in item["box_xyxy"]]
        x1 = max(0, min(w - 1, x1))
        y1 = max(0, min(h - 1, y1))
        x2 = max(0, min(w - 1, x2))
        y2 = max(0, min(h - 1, y2))
        conf = float(item["confidence"])
        color, _ = _band_color_bgr(conf)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        tag = f"{item['track_id'] or 'T?'} {conf * 100:.1f}%"
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        ty = max(th + 8, y1)
        cv2.rectangle(out, (x1, ty - th - 8), (min(w - 1, x1 + tw + 8), ty), color, -1)
        cv2.putText(out, tag, (x1 + 4, ty - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)

    highest = max((c["confidence"] for c in candidates), default=None)
    high_str = f"{highest * 100:.1f}%" if highest is not None else "N/A"
    banner = (
        f"SAMPLED @ {rel_s:06.2f}s (PTS {pts_s:.2f}s | f#{frame_idx}) | "
        f"Candidates: {len(candidates)} | Highest: {high_str} | E02/{device_label} | DIAGNOSTIC"
    )
    cv2.rectangle(out, (0, 0), (w, 34), (20, 35, 42), -1)
    cv2.putText(out, banner, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (235, 250, 245), 1, cv2.LINE_AA)
    return out


def _draw_unsampled_overlay(
    canvas: np.ndarray,
    *,
    rel_s: float,
    pts_s: float,
    frame_idx: int,
    last_sampled_s: float | None,
    last_count: int,
) -> np.ndarray:
    out = canvas.copy()
    w = out.shape[1]
    last_str = f"{last_sampled_s:.2f}s" if last_sampled_s is not None else "none"
    banner = (
        f"UN-SAMPLED @ {rel_s:06.2f}s (PTS {pts_s:.2f}s | f#{frame_idx}) | "
        f"Last sample {last_str} ({last_count} cand.) | No stale boxes shown"
    )
    cv2.rectangle(out, (0, 0), (w, 34), (35, 38, 42), -1)
    cv2.putText(out, banner, (10, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (195, 205, 210), 1, cv2.LINE_AA)
    return out


def _save_plots(
    out_dir: Path,
    sampled_rows: list[dict],
    all_confidences: list[float],
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # 1) Confidence distribution
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    if all_confidences:
        pct = [c * 100.0 for c in all_confidences]
        bins = list(range(40, 105, 5))
        ax.hist(pct, bins=bins, color="#087e78", edgecolor="#142f38", alpha=0.88)
        ax.axvline(70, color="#b96c2c", linestyle="--", linewidth=1.2, label="70% yellow/red threshold")
        ax.axvline(90, color="#096542", linestyle="--", linewidth=1.2, label="90% green threshold")
        ax.legend(frameon=False, fontsize=9)
    else:
        ax.text(0.5, 0.5, "No detections above threshold", ha="center", va="center", transform=ax.transAxes)
    ax.set_title("E02 Teacher Candidate Confidence Distribution (conf >= 0.449)")
    ax.set_xlabel("Confidence (%)")
    ax.set_ylabel("Detection count")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_dir / "confidence_distribution.png")
    plt.close(fig)

    # 2) Candidate count over time
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    if sampled_rows:
        ts = [r["relative_seconds"] for r in sampled_rows]
        counts = [r["candidate_count"] for r in sampled_rows]
        ax.step(ts, counts, where="post", color="#142f38", linewidth=1.5)
        ax.fill_between(ts, counts, step="post", color="#67d4c3", alpha=0.3)
        ax.set_ylim(bottom=0, top=max(counts) + 1)
    ax.set_title("Teacher Candidate Count Over Time (Sampled Frames)")
    ax.set_xlabel("Relative video time (seconds)")
    ax.set_ylabel("Detected teacher candidates")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_dir / "candidate_count_over_time.png")
    plt.close(fig)


def run_diagnostic(
    *,
    video_path: Path,
    checkpoint_path: Path,
    out_dir: Path,
    device: str = "mps",
    imgsz: int = 640,
    conf: float = 0.449,
    nms_iou: float = 0.70,
    sample_fps: float = 2.0,
    start_seconds: float = 0.0,
    max_seconds: float | None = 60.0,
) -> dict:
    if not video_path.is_file():
        raise FileNotFoundError(f"Video not found: {video_path}")
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    with checkpoint_path.open("rb") as fh:
        ckpt_sha = hashlib.file_digest(fh, "sha256").hexdigest()

    # Use registered ModelSpec if checkpoint matches selected_teacher, else direct spec.
    reg_spec = selected_teacher(ROOT)
    if reg_spec.sha256 == ckpt_sha:
        spec = ModelSpec(
            reg_spec.identifier,
            reg_spec.version,
            reg_spec.backend,
            checkpoint_path.resolve(),
            reg_spec.label,
            ckpt_sha,
            reg_spec.task,
            reg_spec.class_id,
        )
    else:
        spec = ModelSpec("YOLO11-teacher", checkpoint_path.stem, "ultralytics", checkpoint_path.resolve(), "teacher", ckpt_sha)

    detector = LocalDetector(
        spec,
        threshold=conf,
        device=device,
        candidate_threshold=conf,
        resolution=imgsz,
        nms_iou=nms_iou,
    )
    period = 1.0 / sample_fps
    fusion = Fusion(
        detector,
        person=None,  # Explicitly no student/person tracking under governance scope.
        cadence=1,
        nms=nms_iou,
        resolution=imgsz,
        role_confirmation_confidence=conf,
        measurement_mode="recorded_neural",
        configuration={
            "imgsz": imgsz,
            "confidence_threshold": conf,
            "nms_iou": nms_iou,
            "sample_fps": sample_fps,
            "requested_device": device,
        },
        sampling_period=period,
        model_checksum=ckpt_sha,
    )
    tracker = TrackManager(
        config=TrackingConfig(
            association_iou=0.35,
            high_confidence_threshold=conf,
            low_confidence_threshold=conf,
            new_track_threshold=conf,
            confirmation_observations=1,
            lost_track_retention_seconds=8.0,
            interruption_gap_seconds=2.5,
        )
    )

    cap = cv2.VideoCapture(str(video_path), cv2.CAP_FFMPEG)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_video_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if not math.isfinite(fps) or fps <= 0:
        cap.release()
        raise RuntimeError(f"Invalid video FPS: {fps}")

    effective_fps = _estimate_stream_fps(video_path, fps)
    stride = max(1, round(effective_fps / sample_fps))
    sample_interval = 1.0 / sample_fps

    if start_seconds > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, start_seconds * 1000.0)

    out_video_path = out_dir / "annotated_output.mp4"
    writer, codec_used = _open_writer(out_video_path, effective_fps, width, height)

    normalizer = TimestampNormalizer()
    origin: float | None = None
    prev_rel = -1.0
    frame_idx = 0
    last_emitted_idx: int | None = None
    last_sampled_rel: float | None = None
    last_count = 0

    sampled_rows: list[dict] = []
    all_confidences: list[float] = []
    unique_tracks: set[str] = set()
    representative_candidates: dict[str, tuple[float, np.ndarray, list[dict]]] = {}
    wall_started = perf_counter()

    try:
        while True:
            t_dec0 = perf_counter()
            ok, image = cap.read()
            decode_s = perf_counter() - t_dec0
            if not ok:
                break

            pos_msec = cap.get(cv2.CAP_PROP_POS_MSEC)
            pts_s = pos_msec / 1000.0 if math.isfinite(pos_msec) else frame_idx / effective_fps
            if origin is None:
                origin = pts_s if math.isfinite(pts_s) else 0.0
            rel_raw = pts_s - origin
            if not math.isfinite(rel_raw) or rel_raw <= prev_rel:
                rel_raw = max(frame_idx / effective_fps, prev_rel + 1.0 / effective_fps)
            prev_rel = rel_raw
            rel_s = normalizer.normalize(SourceTimestamp(rel_raw, TimestampKind.RELATIVE_SECONDS)).source_seconds

            if max_seconds is not None and rel_s > max_seconds:
                break

            is_sample = last_sampled_rel is None or (rel_s - last_sampled_rel) >= sample_interval - 1e-6
            if is_sample:
                skipped = 0 if last_emitted_idx is None else max(0, frame_idx - last_emitted_idx - 1)
                pkt = Frame(frame_idx, rel_s, image, decode_seconds=decode_s, skipped_frames=skipped, source_pts_seconds=pts_s)
                fused = fusion.predict(pkt)
                from classpulse.tracking import Detection

                dets = [
                    Detection(
                        rel_s,
                        row.teacher.box,
                        row.teacher.confidence,
                        row.teacher.track_id,
                        ambiguous=row.ambiguous,
                        role_eligible=row.role_eligible,
                    )
                    for row in fused
                ]
                tracked = tracker.update(dets, timestamp=rel_s)

                candidates_out = []
                # Pair fused detections with active track IDs by observation box/confidence.
                for tr in tracked:
                    obs = tr.observations[-1]
                    if obs.timestamp == rel_s:
                        unique_tracks.add(tr.track_id)
                        all_confidences.append(obs.confidence)
                        color, band = _band_color_bgr(obs.confidence)
                        candidates_out.append(
                            {
                                "track_id": tr.track_id,
                                "parent_track_id": tr.parent_id,
                                "transition": tr.transition,
                                "confidence": round(obs.confidence, 6),
                                "confidence_percent": round(obs.confidence * 100.0, 2),
                                "confidence_color": band,
                                "box_xyxy": [round(float(v), 2) for v in obs.box],
                            }
                        )
                candidates_out.sort(key=lambda c: c["confidence"], reverse=True)
                last_emitted_idx = frame_idx
                last_sampled_rel = rel_s
                last_count = len(candidates_out)

                annotated = _draw_sampled_overlay(
                    image,
                    rel_s=rel_s,
                    pts_s=pts_s,
                    frame_idx=frame_idx,
                    candidates=candidates_out,
                    device_label=str(detector.actual_device or device),
                )
                writer.write(annotated)

                timing = detector.last_timing or {}
                row = {
                    "frame_index": frame_idx,
                    "relative_seconds": round(rel_s, 4),
                    "raw_pts_seconds": round(pts_s, 4),
                    "sampled": True,
                    "candidate_count": len(candidates_out),
                    "highest_confidence": candidates_out[0]["confidence"] if candidates_out else None,
                    "highest_confidence_percent": candidates_out[0]["confidence_percent"] if candidates_out else None,
                    "track_ids": [c["track_id"] for c in candidates_out],
                    "confidences_percent": [c["confidence_percent"] for c in candidates_out],
                    "preprocessing_ms": timing.get("preprocessing_ms"),
                    "inference_ms": timing.get("inference_ms"),
                    "postprocessing_ms": timing.get("postprocessing_ms"),
                    "candidates": candidates_out,
                }
                sampled_rows.append(row)

                # Track representative frames for failure & qualitative review.
                if "first_sampled" not in representative_candidates:
                    representative_candidates["first_sampled"] = (rel_s, annotated.copy(), candidates_out)
                if candidates_out:
                    top_c = candidates_out[0]["confidence"]
                    low_c = candidates_out[-1]["confidence"]
                    if "highest_confidence" not in representative_candidates or top_c > representative_candidates["highest_confidence"][2][0]["confidence"]:
                        representative_candidates["highest_confidence"] = (rel_s, annotated.copy(), candidates_out)
                    if "lowest_confidence" not in representative_candidates or low_c < representative_candidates["lowest_confidence"][2][-1]["confidence"]:
                        representative_candidates["lowest_confidence"] = (rel_s, annotated.copy(), candidates_out)
                    if len(candidates_out) > len(representative_candidates.get("max_candidates", (0, None, []))[2]):
                        representative_candidates["max_candidates"] = (rel_s, annotated.copy(), candidates_out)
                    if any(c["transition"] in ("fragment", "discontinuity", "provisional_reset") for c in candidates_out) and "track_switch" not in representative_candidates:
                        representative_candidates["track_switch"] = (rel_s, annotated.copy(), candidates_out)
                elif "zero_candidates" not in representative_candidates:
                    representative_candidates["zero_candidates"] = (rel_s, annotated.copy(), candidates_out)
                if len(sampled_rows) % 40 == 0:
                    representative_candidates[f"sample_t{int(round(rel_s)):04d}s"] = (rel_s, annotated.copy(), candidates_out)
            else:
                annotated = _draw_unsampled_overlay(
                    image,
                    rel_s=rel_s,
                    pts_s=pts_s,
                    frame_idx=frame_idx,
                    last_sampled_s=last_sampled_rel,
                    last_count=last_count,
                )
                writer.write(annotated)

            frame_idx += 1
    finally:
        wall_elapsed = perf_counter() - wall_started
        cap.release()
        writer.release()
        fusion.close()

    # Save representative PNG frames
    saved_rep_frames = {}
    for key, (ts, frame_img, cands) in representative_candidates.items():
        fname = f"{key}.png"
        cv2.imwrite(str(frames_dir / fname), frame_img)
        saved_rep_frames[key] = {
            "path": str(frames_dir / fname),
            "relative_seconds": round(ts, 3),
            "candidate_count": len(cands),
            "confidences_percent": [c["confidence_percent"] for c in cands],
            "track_ids": [c["track_id"] for c in cands],
        }

    # Confidence distribution & count stats
    bands = Counter(_band_color_bgr(c)[1] for c in all_confidences)
    conf_stats = {
        "total_detections": len(all_confidences),
        "unique_anonymous_tracks": len(unique_tracks),
        "bands": {
            "green_ge_90pct": bands.get("green", 0),
            "yellow_70_to_90pct": bands.get("yellow", 0),
            "red_lt_70pct": bands.get("red", 0),
        },
        "min_percent": round(min(all_confidences) * 100.0, 2) if all_confidences else None,
        "median_percent": round(float(np.median(all_confidences)) * 100.0, 2) if all_confidences else None,
        "mean_percent": round(float(np.mean(all_confidences)) * 100.0, 2) if all_confidences else None,
        "p95_percent": round(float(np.percentile(all_confidences, 95)) * 100.0, 2) if all_confidences else None,
        "max_percent": round(max(all_confidences) * 100.0, 2) if all_confidences else None,
    }
    counts = [r["candidate_count"] for r in sampled_rows]
    count_hist = dict(sorted(Counter(counts).items()))
    perf_snap = fusion.metrics_snapshot()
    rss_bytes = _peak_rss_bytes()

    # Write CSVs
    with (out_dir / "detections.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "frame_index", "relative_seconds", "raw_pts_seconds", "sampled",
            "candidate_count", "highest_confidence_percent", "track_ids",
            "confidences_percent", "preprocessing_ms", "inference_ms", "postprocessing_ms", "candidates_json",
        ])
        for r in sampled_rows:
            w.writerow([
                r["frame_index"], r["relative_seconds"], r["raw_pts_seconds"], r["sampled"],
                r["candidate_count"], r["highest_confidence_percent"],
                ";".join(r["track_ids"]), ";".join(str(x) for x in r["confidences_percent"]),
                r["preprocessing_ms"], r["inference_ms"], r["postprocessing_ms"],
                json.dumps(r["candidates"]),
            ])

    with (out_dir / "candidate_count_over_time.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["relative_seconds", "raw_pts_seconds", "frame_index", "candidate_count", "highest_confidence_percent"])
        for r in sampled_rows:
            w.writerow([r["relative_seconds"], r["raw_pts_seconds"], r["frame_index"], r["candidate_count"], r["highest_confidence_percent"]])

    _save_plots(out_dir, sampled_rows, all_confidences)

    summary = {
        "governance": {
            "authorization_reference": "GGI-EMAIL-2026-12-02-SAMPLE-DATASET",
            "evidenced_scopes": ["local_video_inspection", "sample_frame_extraction", "local_annotation"],
            "lecture_reporting_performed": False,
            "student_tracking_performed": False,
            "facial_recognition_performed": False,
            "audio_captured": False,
            "accuracy_claims": "None — precision, recall, and accuracy require independently annotated ground truth.",
        },
        "input_video": {
            "path": str(video_path),
            "resolution": [width, height],
            "reported_header_fps": fps,
            "measured_stream_fps": effective_fps,
            "total_frames_header": total_video_frames,
            "start_seconds": start_seconds,
            "max_seconds": max_seconds,
        },
        "model": {
            "identifier": spec.identifier,
            "version": spec.version,
            "checkpoint": str(checkpoint_path),
            "sha256": ckpt_sha,
            "imgsz": imgsz,
            "confidence_threshold": conf,
            "nms_iou": nms_iou,
            "requested_device": device,
            "actual_device": perf_snap.get("actual_device"),
        },
        "sampling": {
            "target_sample_fps": sample_fps,
            "stride_frames_approx": stride,
            "actual_sample_fps": round(len(sampled_rows) / max(prev_rel, 1e-6), 4) if sampled_rows else 0.0,
            "total_frames_decoded_and_written": frame_idx,
            "sampled_frames_inferred": len(sampled_rows),
        },
        "performance": {
            "wall_seconds_total": round(wall_elapsed, 3),
            "effective_sampled_inference_fps": perf_snap.get("effective_processing_fps"),
            "effective_full_video_write_fps": round(frame_idx / wall_elapsed, 2) if wall_elapsed > 0 else None,
            "model_initialization_latency_ms": perf_snap.get("model_initialization_latency_ms"),
            "detector_latency_by_model_ms": perf_snap.get("detector_latency_by_model_ms"),
            "decode_latency_ms_total": perf_snap.get("decode_latency_ms"),
            "p50_sampled_pipeline_ms": perf_snap.get("p50_total_latency_ms"),
            "p95_sampled_pipeline_ms": perf_snap.get("p95_total_latency_ms"),
            "peak_process_rss_bytes": rss_bytes,
            "peak_process_rss_mib": round(rss_bytes / (1024 * 1024), 2),
        },
        "confidence_distribution": conf_stats,
        "candidate_count_summary": {
            "min": min(counts) if counts else 0,
            "mean": round(float(np.mean(counts)), 3) if counts else 0.0,
            "max": max(counts) if counts else 0,
            "zero_candidate_sampled_frames": count_hist.get(0, 0),
            "multi_candidate_sampled_frames": sum(v for k, v in count_hist.items() if k >= 2),
            "histogram": count_hist,
        },
        "outputs": {
            "annotated_video": str(out_video_path),
            "video_codec": codec_used,
            "detections_csv": str(out_dir / "detections.csv"),
            "detections_json": str(out_dir / "detections.json"),
            "candidate_count_csv": str(out_dir / "candidate_count_over_time.csv"),
            "confidence_plot": str(out_dir / "confidence_distribution.png"),
            "candidate_count_plot": str(out_dir / "candidate_count_over_time.png"),
            "representative_frames": saved_rep_frames,
        },
        "sampled_observations": sampled_rows,
    }
    (out_dir / "detections.json").write_text(json.dumps(summary, indent=2, allow_nan=False))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=DEFAULT_VIDEO)
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "private-data/model-testing/e02_exam_60s")
    parser.add_argument("--device", default="mps")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=0.449)
    parser.add_argument("--iou", type=float, default=0.70)
    parser.add_argument("--sample-fps", type=float, default=2.0)
    parser.add_argument("--start-seconds", type=float, default=0.0)
    parser.add_argument("--max-seconds", type=float, default=60.0)
    parser.add_argument("--full", action="store_true", help="Process the complete video instead of --max-seconds.")
    args = parser.parse_args()

    max_s = None if args.full else args.max_seconds
    result = run_diagnostic(
        video_path=args.video,
        checkpoint_path=args.checkpoint,
        out_dir=args.out_dir,
        device=args.device,
        imgsz=args.imgsz,
        conf=args.conf,
        nms_iou=args.iou,
        sample_fps=args.sample_fps,
        start_seconds=args.start_seconds,
        max_seconds=max_s,
    )
    compact = {k: v for k, v in result.items() if k != "sampled_observations"}
    print(json.dumps(compact, indent=2))


if __name__ == "__main__":
    main()

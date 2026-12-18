#!/usr/bin/env python3
"""Resumable 36-video genuine classroom benchmark runner for ClassPulse AI."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from classpulse.analysis_report import generate_report  # noqa: E402
from classpulse.detectors import Frame, LocalDetector, ModelSpec  # noqa: E402
from classpulse.fusion import Fusion  # noqa: E402
from classpulse.monitor import Monitor  # noqa: E402
from classpulse.repositories import StudioRepository  # noqa: E402
from classpulse.session import Session  # noqa: E402
from classpulse.tracking import UltralyticsByteTrackAdapter  # noqa: E402


def _rss_mb() -> float:
    out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True).strip()
    return round(int(out) / 1024.0, 1)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _collect_videos() -> list[dict]:
    candidates: list[tuple[str, str, str, Path]] = []
    for p in sorted((ROOT / "private-data/external-testing/originals/mass_doe").glob("*.mp4")):
        candidates.append(("Mass DOE", f"https://youtu.be/{p.stem}", "Public Calibration Video", p))
    for part in ("development", "held_out"):
        for p in sorted((ROOT / f"private-data/external-testing/normalized/{part}").glob("ouc_*.mp4")):
            candidates.append(("OUC-CGE", "https://doi.org/10.17605/OSF.IO/BRD2C", "OSF Non-Commercial", p))
        for p in sorted((ROOT / f"private-data/external-testing/normalized/{part}").glob("ev_*.mp4")):
            candidates.append(("EVENT-CLASS", "https://mx.gti.ssr.upm.es/data/event-class", "Research / Academic", p))
    for p in sorted((ROOT / "private-data/external-testing/originals/mit_ocw").glob("*.mp4")):
        candidates.append(("MIT OCW 18.06SC", "https://ocw.mit.edu/courses/18-06sc-linear-algebra-fall-2011/", "CC BY-NC-SA 4.0", p))

    seen_sha: set[str] = set()
    manifest: list[dict] = []
    for source, url, licence, path in candidates:
        sha = _sha256(path)
        if sha in seen_sha:
            continue
        seen_sha.add(sha)
        cap = cv2.VideoCapture(str(path))
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        finally:
            cap.release()
        dur = round(nframes / fps, 2) if fps > 0 else 0.0
        manifest.append({
            "video_id": path.stem,
            "source": source,
            "source_url": url,
            "licence": licence,
            "filename": path.name,
            "path": str(path.relative_to(ROOT)),
            "sha256": sha,
            "duration_seconds": dur,
            "resolution": f"{w}x{h}",
            "native_fps": round(fps, 2),
            "stationary_cctv": source in {"OUC-CGE", "EVENT-CLASS"},
            "ground_truth_status": (
                "58_frame_human_reviewed" if path.name == "MIT18_06SC_110526_B2_300k.mp4" else "unlabelled_video_only"
            ),
        })
    return manifest


def _iter_video_frames(cap: cv2.VideoCapture, fps: float, stride: int):
    fidx = 0
    sidx = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        if fidx % stride == 0:
            ts = fidx / fps
            yield Frame(identifier=sidx, timestamp=ts, image=img, source_pts_seconds=ts)
            sidx += 1
        fidx += 1


def _make_frame_collector(confs: list[float]):
    stats: dict[str, float | int | None] = {"yes": 0, "total": 0, "first_conf_ts": None}

    def _on_frame(_pkt, obs, _d):
        stats["total"] = int(stats["total"] or 0) + 1
        if obs.get("role_confirmed"):
            stats["yes"] = int(stats["yes"] or 0) + 1
            if stats["first_conf_ts"] is None and obs.get("source_video_seconds") is not None:
                stats["first_conf_ts"] = float(obs["source_video_seconds"])
            if obs.get("confidence") is not None:
                confs.append(float(obs["confidence"]))

    return stats, _on_frame


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="hybrid_g2")
    parser.add_argument("--results-file", default="private-data/external-testing/results/36_video_benchmark.json")
    args = parser.parse_args()
    manifest_path = ROOT / "private-data/external-testing/manifests/36_video_manifest.json"
    results_path = ROOT / args.results_file
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.parent.mkdir(parents=True, exist_ok=True)

    manifest = _collect_videos()
    manifest_path.write_text(json.dumps({"count": len(manifest), "videos": manifest}, indent=2))
    print(f"[benchmark] Manifest written: {len(manifest)} distinct videos, total duration={sum(v['duration_seconds'] for v in manifest)/60:.1f} min")

    existing = {}
    if results_path.is_file():
        try:
            for row in json.loads(results_path.read_text()).get("results", []):
                if row.get("status") == "completed":
                    existing[row["sha256"]] = row
        except Exception:
            pass

    spec = ModelSpec.from_config(json.loads((ROOT / "configs/selected-model.json").read_text()), ROOT)
    pspec = ModelSpec.from_config(json.loads((ROOT / "configs/person_detector.json").read_text()), ROOT)
    prof, _tid, tcfg, _rid, rcfg, _dev = Monitor.recorded_baseline(ROOT, profile_id=args.profile)
    repo = StudioRepository()

    results = list(existing.values())
    for idx, item in enumerate(manifest, 1):
        if item["sha256"] in existing:
            print(f"[{idx}/{len(manifest)}] Skipping already completed: {item['filename']}")
            continue
        vpath = ROOT / item["path"]
        dur = max(1.0, float(item["duration_seconds"]))
        # Sample at 2 FPS for long videos (>120s) and 5 FPS for short CCTV clips (<=120s)
        sample_fps = 2.0 if dur > 120.0 else 5.0
        period = 1.0 / sample_fps

        cap = cv2.VideoCapture(str(vpath))
        if not cap.isOpened():
            cap.release()
            print(f"[{idx}/{len(manifest)}] Failed to open video: {item['filename']}")
            continue
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        stride = max(1, round(fps / sample_fps))

        tdet = LocalDetector(spec, prof.role_confirmation_confidence, "mps", candidate_threshold=prof.candidate_confidence, resolution=prof.image_size, nms_iou=prof.nms_iou)
        pdet = LocalDetector(pspec, 0.25, "mps", candidate_threshold=0.25, resolution=prof.image_size, nms_iou=0.70)
        fus = Fusion(tdet, person=pdet, cadence=1, nms=prof.nms_iou, preserve_teacher_candidates=(args.profile != "hybrid_g3"), role_confirmation_confidence=prof.role_confirmation_confidence, sampling_period=period, model_checksum=spec.sha256)
        sess = Session(ROOT / "private-data/runtime", dur, period, fus, threshold=prof.candidate_confidence, role_confirmation_threshold=prof.role_confirmation_confidence, tracking_association_iou=prof.tracking_association_iou, tracking_config=tcfg, role_intelligence_config=rcfg, role_profile_id=args.profile, room=f"Benchmark ({item['source']})")
        sess.backend_tracker = UltralyticsByteTrackAdapter(
            track_high_thresh=0.35,
            track_low_thresh=0.10,
            new_track_thresh=0.25,
            track_buffer_seconds=2.5 if tcfg.allow_track_recovery else None,
            frame_rate=sample_fps,
        )
        sess.metadata.update(source_mode="recorded_neural", standalone=True, benchmark_source=item["source"], sanitized_url=item["filename"])

        confs: list[float] = []
        stats, on_frame_cb = _make_frame_collector(confs)
        sess.on_frame = on_frame_cb
        repo.create_analysis(sess.id, None, model_profile=args.profile)
        t0 = time.perf_counter()
        try:
            snap = sess.run(_iter_video_frames(cap, fps, stride))
        finally:
            cap.release()
        elapsed = time.perf_counter() - t0
        repo.save_snapshot(snap)
        generate_report(ROOT, sess.id, channel=None)
        snap["report_ready"] = True
        snap["report_status"] = "ready"
        repo.save_snapshot(snap)

        obs_yes = int(stats["yes"] or 0)
        obs_total = int(stats["total"] or 0)
        first_conf_ts = stats["first_conf_ts"]
        row = {
            **item,
            "status": "completed",
            "session_id": sess.id,
            "sample_fps": sample_fps,
            "sampled_frames": obs_total,
            "teacher_yes_frames": obs_yes,
            "predicted_presence_pct": round(100.0 * obs_yes / max(1, obs_total), 2),
            "mean_confidence_pct": round(100.0 * sum(confs) / len(confs), 2) if confs else None,
            "first_confirmed_ts": round(float(first_conf_ts), 2) if first_conf_ts is not None else None,
            "processing_seconds": round(elapsed, 2),
            "effective_fps": round(obs_total / max(0.001, elapsed), 2),
            "rss_mb": _rss_mb(),
            "report_json_path": f"private-data/outputs/{sess.id}/report.json",
            "report_pdf_path": f"private-data/outputs/{sess.id}/report.pdf",
        }
        results.append(row)
        tmp_res = results_path.with_suffix(".tmp")
        tmp_res.write_text(json.dumps({"count": len(results), "results": results}, indent=2))
        os.replace(tmp_res, results_path)
        print(f"[{idx}/{len(manifest)}] {item['filename']:28s} dur={dur:6.1f}s | YES={obs_yes:4d}/{obs_total:4d} ({row['predicted_presence_pct']:5.1f}%) | eff_fps={row['effective_fps']:5.1f} | RSS={row['rss_mb']}MB")

        gc.collect()
        try:
            import torch
            if hasattr(torch, "mps") and torch.backends.mps.is_available():
                torch.mps.empty_cache()
        except Exception:
            pass


if __name__ == "__main__":
    main()

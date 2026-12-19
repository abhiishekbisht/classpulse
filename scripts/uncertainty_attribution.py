"""Duration-weighted uncertainty reason attribution for ClassPulse recordings."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import resource
import statistics
import time

import cv2

from classpulse.detectors import Frame, LocalDetector, ModelSpec
from classpulse.fusion import Fusion
from classpulse.intelligence import RoleIntelligenceConfig
from classpulse.session import Session
from classpulse.tracking import TrackingConfig, UltralyticsByteTrackAdapter


def reconcile_unknown_reasons(samples: list[dict], ledger_intervals: list[dict], period: float) -> tuple[dict[str, float], float]:
    """Attribute mutually exclusive canonical unknown intervals to primary sample reasons."""
    unknown_segs = [
        (float(seg["start"]), float(seg["end"]))
        for seg in ledger_intervals
        if str(seg.get("state")) in {"unknown", "uncertain"}
    ]
    reason_durations: dict[str, float] = {}
    for us, ue in unknown_segs:
        # Find samples overlapping [us, ue)
        matched = False
        for i, s in enumerate(samples):
            s0 = float(s["t"])
            s1 = float(samples[i + 1]["t"]) if i + 1 < len(samples) else s0 + period
            ov = max(0.0, min(ue, s1) - max(us, s0))
            if ov <= 0.0:
                continue
            matched = True
            cat = _categorize_reason(str(s.get("reason") or "unresolved"))
            reason_durations[cat] = reason_durations.get(cat, 0.0) + ov
        if not matched:
            reason_durations["unresolved"] = reason_durations.get("unresolved", 0.0) + (ue - us)
    total_canonical_unknown = sum(e - s for s, e in unknown_segs)
    return {k: round(v, 3) for k, v in sorted(reason_durations.items(), key=lambda x: -x[1])}, round(total_canonical_unknown, 3)


def _categorize_reason(reason: str) -> str:
    if reason == "physical_track_unobserved":
        return "no_current_person_or_track_lost"
    if reason == "physical_correspondence_unverified":
        return "track_association_rejected"
    if reason == "insufficient_teacher_evidence":
        return "no_viable_teacher_candidate"
    if reason == "sustained_contradictory_role_evidence":
        return "contradictory_role_evidence"
    if reason == "accumulated_role_evidence_expired":
        return "temporal_evidence_expired"
    if reason == "temporarily_unobserved":
        return "short_occlusion_unreconciled"
    if reason == "competing_candidate_at_different_scale":
        return "competing_teacher_candidate"
    return reason


def analyze_recording(video_path: Path, out_json: Path, *, target_fps: int = 5, device: str = "mps") -> dict:
    root = Path(__file__).resolve().parents[1]
    role_cfg = RoleIntelligenceConfig(**json.loads((root / "configs/role_intelligence_profiles.json").read_text())["profiles"]["hybrid_g3"])
    track_cfg = replace(TrackingConfig(**json.loads((root / "configs/tracking_profiles.json").read_text())["profiles"]["baseline"]), allow_track_recovery=True)
    t_spec = ModelSpec.from_config(json.loads((root / "configs/selected-model.json").read_text()), root)
    p_spec = ModelSpec.from_config(json.loads((root / "configs/person_detector.json").read_text()), root)
    teacher_det = LocalDetector(t_spec, 0.449, candidate_threshold=0.10, device=device, resolution=640, nms_iou=0.50)
    person_det = LocalDetector(p_spec, 0.25, candidate_threshold=0.25, device=device, resolution=640, nms_iou=0.70)

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total_frames / fps
    stride = max(1, round(fps / float(target_fps)))
    period = stride / fps

    samples: list[dict] = []

    def on_frame(_frame, row: dict, _dur: float) -> None:
        obs = row.get("observation") or {}
        samples.append({
            "t": float(row.get("source_video_seconds") or obs.get("source_timestamp_seconds") or 0.0),
            "state": str(row.get("observation_state") or obs.get("state") or "unknown"),
            "reason": str(obs.get("support_reason") or "unresolved"),
            "tc": obs.get("teacher_confidence"),
            "pc": obs.get("person_confidence"),
            "assoc": obs.get("association_score"),
            "acc": obs.get("accumulated_role_evidence"),
            "tid": obs.get("track_id"),
            "role_est": bool(obs.get("role_established")),
            "cand_cnt": int(row.get("candidate_count") or 0),
        })

    def frame_gen():
        idx = 0
        while True:
            ok, img = cap.read()
            if not ok:
                break
            if idx % stride == 0:
                yield Frame(idx, idx / fps, img, source_pts_seconds=idx / fps)
            idx += 1
        cap.release()

    fusion = Fusion(
        teacher_det, person_det, cadence=1, nms=0.50, association=0.35,
        role_confirmation_confidence=0.449, resolution=640,
        preserve_teacher_candidates=True,
    )
    sess = Session(
        root / "private-data/runtime", duration, period, fusion,
        tracking=True, tracking_config=track_cfg, role_intelligence_config=role_cfg,
        role_profile_id="hybrid_g3", contextual_role=True, behavioral_diagnostics=True,
        persistence=False, on_frame=on_frame,
    )
    sess.backend_tracker = UltralyticsByteTrackAdapter(
        track_high_thresh=0.35, track_low_thresh=0.10, new_track_thresh=0.25,
        track_buffer_seconds=2.5, frame_rate=1.0 / period,
    )
    t0 = time.perf_counter()
    res = sess.run(frame_gen())
    elapsed = time.perf_counter() - t0
    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)

    ledger_intervals = (res.get("presence_ledger") or {}).get("intervals") or []
    canonical_reasons, canonical_unknown_s = reconcile_unknown_reasons(samples, ledger_intervals, period)

    # Track fresh acquisition & switch events
    acq_events: list[dict] = []
    prev_tid = None
    prev_sup_t = None
    for s in samples:
        if s["state"] in {"present", "inferred"} and s["tid"] and s["tid"] != prev_tid:
            if prev_tid is not None:
                acq_events.append({
                    "prev_track_id": prev_tid,
                    "prev_last_supported_s": round(prev_sup_t, 3) if prev_sup_t is not None else None,
                    "new_track_id": s["tid"],
                    "acquisition_s": round(s["t"], 3),
                    "reason": s["reason"],
                    "tc": s["tc"],
                    "assoc": s["assoc"],
                    "acc": s["acc"],
                })
            prev_tid = s["tid"]
        if s["state"] in {"present", "inferred"}:
            prev_sup_t = s["t"]

    # Duration-weighted reason attribution for sample-level unknown observations
    reason_durations: dict[str, float] = {}
    reason_counts = Counter()
    episodes: list[dict] = []
    cur_ep: list[dict] = []
    for i, s in enumerate(samples):
        dt = (samples[i + 1]["t"] - s["t"]) if i + 1 < len(samples) else period
        if s["state"] == "unknown":
            cat = _categorize_reason(s["reason"])
            reason_durations[cat] = reason_durations.get(cat, 0.0) + dt
            reason_counts[cat] += 1
            cur_ep.append(s)
        else:
            if cur_ep:
                ep_dur = (cur_ep[-1]["t"] - cur_ep[0]["t"]) + period
                episodes.append({
                    "start_s": round(cur_ep[0]["t"], 2),
                    "end_s": round(cur_ep[-1]["t"] + period, 2),
                    "duration_s": round(ep_dur, 2),
                    "dominant_reason": Counter(x["reason"] for x in cur_ep).most_common(1)[0][0],
                })
                cur_ep = []
    if cur_ep:
        ep_dur = (cur_ep[-1]["t"] - cur_ep[0]["t"]) + period
        episodes.append({
            "start_s": round(cur_ep[0]["t"], 2),
            "end_s": round(cur_ep[-1]["t"] + period, 2),
            "duration_s": round(ep_dur, 2),
            "dominant_reason": Counter(x["reason"] for x in cur_ep).most_common(1)[0][0],
        })

    ep_durs = [e["duration_s"] for e in episodes]
    buckets = {"<1s": 0, "1-5s": 0, "5-30s": 0, ">30s": 0}
    for d in ep_durs:
        if d < 1.0:
            buckets["<1s"] += 1
        elif d < 5.0:
            buckets["1-5s"] += 1
        elif d < 30.0:
            buckets["5-30s"] += 1
        else:
            buckets[">30s"] += 1

    transitions = Counter()
    for a, b in zip(samples, samples[1:]):
        if a["state"] != b["state"]:
            transitions[f"{a['state']}->{b['state']}"] += 1

    report = {
        "recording": video_path.name,
        "duration_s": round(duration, 2),
        "target_fps": target_fps,
        "samples": len(samples),
        "wall_s": round(elapsed, 2),
        "realtime_factor": round(duration / max(1e-3, elapsed), 2),
        "peak_rss_mb": round(rss_mb, 1),
        "totals": {k: round(float(v), 2) if isinstance(v, (int, float)) else v for k, v in (res.get("totals") or {}).items()},
        "first_seen": res.get("first_seen"),
        "confirmed_at": res.get("confirmed_at"),
        "unknown_episode_count": len(episodes),
        "unknown_episode_buckets": buckets,
        "unknown_mean_s": round(statistics.mean(ep_durs), 2) if ep_durs else 0.0,
        "unknown_median_s": round(statistics.median(ep_durs), 2) if ep_durs else 0.0,
        "unknown_max_s": round(max(ep_durs), 2) if ep_durs else 0.0,
        "canonical_unknown_s": canonical_unknown_s,
        "canonical_unknown_duration_by_reason_s": canonical_reasons,
        "sample_unknown_duration_by_reason_s": {k: round(v, 2) for k, v in sorted(reason_durations.items(), key=lambda x: -x[1])},
        "sample_unknown_counts_by_reason": dict(reason_counts.most_common()),
        "fresh_acquisition_events_count": len(acq_events),
        "fresh_acquisition_events_sample": acq_events[:15],
        "transitions": dict(transitions.most_common()),
        "top_longest_unknown_episodes": sorted(episodes, key=lambda x: -x["duration_s"])[:10],
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fps", type=int, default=5)
    parser.add_argument("--device", default="mps")
    args = parser.parse_args()
    rep = analyze_recording(args.video, args.out, target_fps=args.fps, device=args.device)
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()

"""Automated pseudo-label generation with strict provenance and leakage guards.

Generates provisional pseudo-labels from complementary ClassPulse signals
(detector confidence, role confirmation, track continuity, candidate margin,
and temporal consistency) while strictly separating automated provenance from
human-verified or externally verified ground truth.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

PROVENANCE_STATES = {
    "original_pretrained",
    "externally_verified",
    "automated_pseudo_label",
    "model_candidate",
    "uncertain_prediction",
    "human_verified",
}


def generate_pseudo_labels_from_session(
    session_dir: Path,
    *,
    min_detector_conf: float = 0.55,
    min_margin: float = 0.12,
    min_streak: int = 3,
) -> dict[str, Any]:
    """Build provisional pseudo-labels from a completed session's observations.csv & report.json."""
    report_path = session_dir / "report.json"
    csv_path = session_dir / "observations.csv"
    if not report_path.is_file() or not csv_path.is_file():
        raise FileNotFoundError(f"Missing report.json or observations.csv in {session_dir}")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        for raw in csv.DictReader(f):
            rows.append(raw)

    accepted_positive: list[dict[str, Any]] = []
    accepted_negative: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    pos_streak: list[dict[str, Any]] = []
    neg_streak: list[dict[str, Any]] = []

    def flush_pos() -> None:
        if len(pos_streak) >= min_streak:
            accepted_positive.extend(pos_streak)
        else:
            for item in pos_streak:
                item["provenance"] = "uncertain_prediction"
                item["rejection_reason"] = "insufficient_temporal_streak"
                rejected.append(item)
        pos_streak.clear()

    def flush_neg() -> None:
        if len(neg_streak) >= min_streak:
            accepted_negative.extend(neg_streak)
        else:
            for item in neg_streak:
                item["provenance"] = "uncertain_prediction"
                item["rejection_reason"] = "insufficient_negative_streak"
                rejected.append(item)
        neg_streak.clear()

    for raw in rows:
        ts = float(raw.get("source_video_seconds") or raw.get("elapsed") or 0.0)
        conf_str = raw.get("confidence") or ""
        conf = float(conf_str) if conf_str not in ("", "None", "null") else None
        role_confirmed = str(raw.get("role_confirmed", "")).lower() == "true"
        cand_count = int(raw.get("candidate_count") or 0)
        obs_state = str(raw.get("observation_state") or "")
        dets = json.loads(raw["detections"]) if raw.get("detections") else []

        # Margin check when multiple teacher candidates exist
        confs = sorted((float(d.get("confidence") or 0.0) for d in dets), reverse=True)
        margin_ok = True if len(confs) <= 1 else (confs[0] - confs[1]) >= min_margin

        if role_confirmed and conf is not None and conf >= min_detector_conf and margin_ok and obs_state in {"present", "model_supported_role"}:
            flush_neg()
            pos_streak.append({
                "timestamp_s": round(ts, 3),
                "label": "teacher_present",
                "detector_confidence": round(conf, 4),
                "candidate_count": cand_count,
                "boxes": [d.get("box") for d in dets[:1] if d.get("box")],
                "provenance": "automated_pseudo_label",
                "reviewed": False,
            })
        elif not role_confirmed and conf is None and obs_state in {"absent", "confirmed_absent"}:
            flush_pos()
            neg_streak.append({
                "timestamp_s": round(ts, 3),
                "label": "teacher_absent",
                "detector_confidence": None,
                "candidate_count": cand_count,
                "boxes": [],
                "provenance": "automated_pseudo_label",
                "reviewed": False,
            })
        else:
            flush_pos()
            flush_neg()
            reason = "low_confidence" if (conf is not None and conf < min_detector_conf) else (
                "competing_candidates_low_margin" if not margin_ok else "ambiguous_or_unconfirmed"
            )
            rejected.append({
                "timestamp_s": round(ts, 3),
                "label": "uncertain",
                "detector_confidence": round(conf, 4) if conf is not None else None,
                "candidate_count": cand_count,
                "provenance": "uncertain_prediction",
                "rejection_reason": reason,
                "reviewed": False,
            })

    flush_pos()
    flush_neg()

    return {
        "schema_version": 1,
        "session_id": report.get("session_id"),
        "recording": (report.get("recording") or {}).get("filename"),
        "provenance": "automated_pseudo_label",
        "reviewed": False,
        "human_verified": False,
        "config": {
            "min_detector_conf": min_detector_conf,
            "min_margin": min_margin,
            "min_streak": min_streak,
        },
        "counts": {
            "total_observations": len(rows),
            "accepted_positive": len(accepted_positive),
            "accepted_negative": len(accepted_negative),
            "rejected_uncertain": len(rejected),
        },
        "positive_samples": accepted_positive,
        "negative_samples": accepted_negative,
        "rejected_samples": rejected[:200],  # bounded diagnostic sample
    }


def write_pseudo_labels(payload: dict[str, Any], out_path: Path) -> Path:
    """Write pseudo-labels safely, refusing to overwrite human-verified annotations."""
    if out_path.is_file():
        existing = json.loads(out_path.read_text(encoding="utf-8"))
        if existing.get("reviewed") is True or existing.get("provenance") == "human_verified":
            raise ValueError(f"Refusing to overwrite human-verified annotation file: {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def split_recordings_without_leakage(recordings: list[str], *, eval_prefixes: tuple[str, ...] = ("Day25", "Mar31")) -> dict[str, list[str]]:
    """Split recordings by classroom/recording prefix so dev and eval sets never leak."""
    dev, eval_set = [], []
    for rec in sorted(set(recordings)):
        name = Path(rec).name
        if any(name.startswith(p) for p in eval_prefixes):
            eval_set.append(rec)
        else:
            dev.append(rec)
    return {"development": dev, "evaluation": eval_set}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate provisional pseudo-labels with provenance from ClassPulse outputs.")
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-conf", type=float, default=0.55)
    parser.add_argument("--min-margin", type=float, default=0.12)
    parser.add_argument("--min-streak", type=int, default=3)
    args = parser.parse_args()
    payload = generate_pseudo_labels_from_session(
        args.session_dir,
        min_detector_conf=args.min_conf,
        min_margin=args.min_margin,
        min_streak=args.min_streak,
    )
    write_pseudo_labels(payload, args.out)
    print(json.dumps({"written": str(args.out), "counts": payload["counts"]}, indent=2))


if __name__ == "__main__":
    main()

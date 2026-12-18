"""Reproducible temporal ground-truth evaluation against ClassPulse report outputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

CONFIRMED_PRESENT_STATES = {"present", "confirmed_present", "model_supported_role"}
INFERRED_PRESENT_STATES = {"inferred", "inferred_present", "temporarily_lost"}
ALL_PRESENT_STATES = CONFIRMED_PRESENT_STATES | INFERRED_PRESENT_STATES
ABSENT_OR_UNCERTAIN_STATES = {"absent", "confirmed_absent", "uncertain"}
MISSING_STATES = {"no_data", "missing_footage"}


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _find_latest_report(outputs_dir: Path, video_names: set[str]) -> Path | None:
    best: tuple[float, Path] | None = None
    if not outputs_dir.is_dir():
        return None
    for rp in outputs_dir.glob("*/report.json"):
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
        except Exception:
            continue
        rec_name = str((data.get("recording") or {}).get("filename") or "")
        if rec_name and rec_name in video_names:
            mtime = rp.stat().st_mtime
            if best is None or mtime > best[0]:
                best = (mtime, rp)
    return best[1] if best else None


def evaluate_pair(manifest: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Compare a single human-reviewed temporal manifest against a ClassPulse report.json."""
    tg = manifest.get("temporal_ground_truth") or {}
    if tg.get("reviewed") is not True:
        raise ValueError("Refusing to evaluate unreviewed temporal ground truth")

    gt_intervals = [
        (float(iv["start_s"]), float(iv["end_s"]), str(iv["category"]))
        for iv in (tg.get("intervals") or [])
    ]
    timeline = [
        (float(seg["start"]), float(seg["end"]), str(seg["state"]))
        for seg in (report.get("timeline") or [])
    ]

    gt_present_s = sum(e - s for s, e, c in gt_intervals if c == "teacher_present")
    gt_absent_s = sum(e - s for s, e, c in gt_intervals if c in {"teacher_absent", "temporarily_outside"})
    pred_confirmed_s = sum(e - s for s, e, st in timeline if st in CONFIRMED_PRESENT_STATES)
    pred_inferred_s = sum(e - s for s, e, st in timeline if st in INFERRED_PRESENT_STATES)
    pred_total_s = pred_confirmed_s + pred_inferred_s
    uncertainty_s = sum(e - s for s, e, st in timeline if st == "uncertain")
    missing_s = sum(e - s for s, e, st in timeline if st in MISSING_STATES)

    false_presence_s = 0.0
    false_absence_s = 0.0
    for gs, ge, gc in gt_intervals:
        for ps, pe, pst in timeline:
            ov = _overlap(gs, ge, ps, pe)
            if ov <= 0.0:
                continue
            if gc in {"teacher_absent", "temporarily_outside"} and pst in ALL_PRESENT_STATES:
                false_presence_s += ov
            elif gc == "teacher_present" and pst in ABSENT_OR_UNCERTAIN_STATES:
                false_absence_s += ov

    present_segs = [(s, e) for s, e, st in timeline if st in ALL_PRESENT_STATES]
    entry_err_s: float | None = None
    exit_err_s: float | None = None
    if tg.get("observable_entry_at") is not None and present_segs:
        entry_err_s = round(present_segs[0][0] - float(tg["observable_entry_at"]), 3)
    if tg.get("observable_exit_at") is not None and present_segs:
        exit_err_s = round(present_segs[-1][1] - float(tg["observable_exit_at"]), 3)

    abs_err_s = abs(pred_total_s - gt_present_s)
    signed_err_s = pred_total_s - gt_present_s
    rel_err = (abs_err_s / gt_present_s) if gt_present_s > 0 else None

    return {
        "session_id": report.get("session_id"),
        "recording": (report.get("recording") or {}).get("filename"),
        "gt_present_s": round(gt_present_s, 3),
        "gt_absent_s": round(gt_absent_s, 3),
        "pred_confirmed_s": round(pred_confirmed_s, 3),
        "pred_inferred_s": round(pred_inferred_s, 3),
        "pred_total_s": round(pred_total_s, 3),
        "abs_duration_error_s": round(abs_err_s, 3),
        "signed_duration_error_s": round(signed_err_s, 3),
        "rel_duration_error": round(rel_err, 4) if rel_err is not None else None,
        "false_presence_s": round(false_presence_s, 3),
        "false_absence_s": round(false_absence_s, 3),
        "uncertainty_coverage_s": round(uncertainty_s, 3),
        "missing_footage_s": round(missing_s, 3),
        "entry_timestamp_error_s": entry_err_s,
        "exit_timestamp_error_s": exit_err_s,
    }


def evaluate_directory(annotations_dir: Path, outputs_dir: Path) -> dict[str, Any]:
    """Evaluate all verified temporal manifests in annotations_dir against outputs_dir."""
    manifests = sorted(annotations_dir.rglob("*_annotation_template.json")) if annotations_dir.is_dir() else []
    pending_temporal: list[str] = []
    missing_reports: list[str] = []
    results: list[dict[str, Any]] = []

    for mp in manifests:
        data = json.loads(mp.read_text(encoding="utf-8"))
        tg = data.get("temporal_ground_truth") or {}
        if tg.get("reviewed") is not True:
            pending_temporal.append(str(mp))
            continue
        video_names: set[str] = set()
        if data.get("source_video"):
            video_names.add(Path(str(data["source_video"])).name)
        if data.get("video_filename"):
            video_names.add(str(data["video_filename"]))
        if data.get("dataset"):
            video_names.add(f"{data['dataset']}.mp4")
        rp = _find_latest_report(outputs_dir, video_names)
        if rp is None:
            missing_reports.append(str(mp))
            continue
        report = json.loads(rp.read_text(encoding="utf-8"))
        row = evaluate_pair(data, report)
        row["manifest"] = str(mp)
        row["report_path"] = str(rp)
        results.append(row)

    aggregate: dict[str, Any] = {}
    if results:
        aggregate = {
            "mean_abs_duration_error_s": round(sum(r["abs_duration_error_s"] for r in results) / len(results), 3),
            "total_false_presence_s": round(sum(r["false_presence_s"] for r in results), 3),
            "total_false_absence_s": round(sum(r["false_absence_s"] for r in results), 3),
        }

    return {
        "verified_temporal_manifests": len(results),
        "pending_unreviewed_manifests": len(pending_temporal),
        "missing_report_matches": len(missing_reports),
        "pending_paths": pending_temporal,
        "results": results,
        "aggregate": aggregate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ClassPulse temporal reports against human-verified ground truth.")
    parser.add_argument("--annotations", type=Path, default=Path("private-data/external-testing/annotations"))
    parser.add_argument("--outputs", type=Path, default=Path("private-data/outputs"))
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    summary = evaluate_directory(args.annotations, args.outputs)
    text = json.dumps(summary, indent=2)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

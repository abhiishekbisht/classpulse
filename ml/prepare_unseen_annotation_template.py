"""Prepare blank human-annotation manifests for genuinely unseen permitted clips and evaluate once human-reviewed.

Never fabricates ground truth or treats model predictions as independent labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import cv2


def prepare_template(video_path: Path, out_dir: Path, *, sample_fps: float = 1.0, max_seconds: float = 60.0) -> Path:
    if not video_path.is_file():
        raise FileNotFoundError(f"Unseen video not found: {video_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / video_path.stem
    frames_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / sample_fps)))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    entries = []
    idx = 0
    saved = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        ts = idx / fps
        if ts > max_seconds:
            break
        if idx % step == 0:
            fname = f"frame_{saved:04d}.jpg"
            cv2.imwrite(str(frames_dir / fname), frame)
            entries.append({
                "id": f"{video_path.stem}_{saved:04d}",
                "recording": video_path.name,
                "frame_file": str(frames_dir / fname),
                "timestamp_s": round(ts, 3),
                "width": width,
                "height": height,
                "reviewed": False,
                "annotator": None,
                "teacher_boxes": None,
                "verified_absent": None,
                "scenario_tags": [],
                "notes": "Human reviewer must populate teacher_boxes (xyxy pixel) or verified_absent=true and set reviewed=true.",
            })
            saved += 1
        idx += 1
    cap.release()

    manifest = {
        "version": "1.0",
        "split": "test",
        "recording_sha256": hashlib.sha256(video_path.read_bytes()).hexdigest(),
        "source_video": str(video_path),
        "sample_fps": sample_fps,
        "lecture_events_gt": {
            "arrival_timestamp_s": None,
            "departure_timestamps_s": [],
            "return_timestamps_s": [],
            "present_seconds": None,
        },
        "frames": entries,
    }
    manifest_path = out_dir / f"{video_path.stem}_annotation_template.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare blank human-annotation manifest for unseen permitted video.")
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("private-data/external-testing/annotations/unseen_pending_review"))
    parser.add_argument("--sample-fps", type=float, default=1.0)
    parser.add_argument("--max-seconds", type=float, default=60.0)
    args = parser.parse_args()
    path = prepare_template(args.video, args.out_dir, sample_fps=args.sample_fps, max_seconds=args.max_seconds)
    print(json.dumps({"template_path": str(path)}, indent=2))


if __name__ == "__main__":
    main()

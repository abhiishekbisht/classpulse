"""Extracted frame-folder import with natural ordering, explicit FPS, validation, and Recording registration."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
from typing import Any
import uuid

import cv2

from .recordings import RecordingCatalog

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def natural_frame_key(path: Path) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path.name)]


def import_frame_folder(
    root: Path,
    folder_path: str | Path,
    *,
    fps: float = 5.0,
    local_test_permitted: bool = False,
) -> dict[str, Any]:
    if not (0.1 <= float(fps) <= 60.0):
        raise ValueError("FPS must be between 0.1 and 60.0.")
    folder = Path(folder_path).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise ValueError(f"Frame folder does not exist: {folder_path}")

    frames = sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS),
        key=natural_frame_key,
    )
    if not frames:
        raise ValueError("No readable image frames (.jpg, .jpeg, .png, .bmp, .webp) found in folder.")

    first = cv2.imread(str(frames[0]))
    if first is None or first.size == 0:
        raise ValueError(f"Cannot decode first frame: {frames[0].name}")
    h, w = first.shape[:2]
    # Ensure even dimensions for H.264 yuv420p
    out_w = w if w % 2 == 0 else w - 1
    out_h = h if h % 2 == 0 else h - 1
    if out_w < 16 or out_h < 16:
        raise ValueError("Frame dimensions are too small.")

    catalog = RecordingCatalog(root)
    rec_dir = catalog.uploads
    rec_dir.mkdir(parents=True, exist_ok=True)
    raw_mp4 = rec_dir / f"folder_{uuid.uuid4().hex[:12]}_raw.mp4"
    final_mp4 = rec_dir / f"folder_{folder.name}_{uuid.uuid4().hex[:8]}.mp4"

    writer = cv2.VideoWriter(str(raw_mp4), cv2.VideoWriter.fourcc(*"mp4v"), float(fps), (out_w, out_h))
    if not writer.isOpened():
        raise RuntimeError("Failed to initialize VideoWriter for frame-folder import.")

    written = 0
    try:
        for fp in frames:
            img = cv2.imread(str(fp))
            if img is None or img.size == 0:
                raise ValueError(f"Corrupt or unreadable image frame: {fp.name}")
            if img.shape[1] != out_w or img.shape[0] != out_h:
                img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
            writer.write(img)
            written += 1
    finally:
        writer.release()

    try:
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(raw_mp4),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(final_mp4),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res.returncode != 0 or not final_mp4.is_file():
            raw_mp4.replace(final_mp4)
    except Exception:
        if raw_mp4.is_file():
            raw_mp4.replace(final_mp4)
    finally:
        if raw_mp4.is_file():
            raw_mp4.unlink(missing_ok=True)

    checksum = hashlib.sha256(final_mp4.read_bytes()).hexdigest()
    row, _duplicate = catalog.add(
        final_mp4,
        source="uploaded",
        checksum=checksum,
        local_test_permitted=local_test_permitted,
        original_filename=f"{folder.name} ({written} frames @ {fps:g} fps).mp4",
    )
    if local_test_permitted:
        validated = catalog.validate(row["id"])
        registered = catalog.get(row["id"])
        if registered is None:
            raise RuntimeError("Frame-folder recording registration disappeared after validation")
        row = {**registered, "validation": validated}
    row["frame_count"] = written
    row["fps"] = float(fps)
    row["ordered_first_frame"] = frames[0].name
    row["ordered_last_frame"] = frames[-1].name
    return row

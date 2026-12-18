"""Read-only integrity labels for previously published report artifacts."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import UUID

INVENTORY_PATH = Path("private-data/runtime/report_integrity_inventory.json")
FORMATS = {"json": "report.json", "csv": "observations.csv", "pdf": "report.pdf"}
BENCHMARK_RESULTS = (
    "36_video_benchmark.json",
    "36_video_benchmark_hybrid_g3.json",
)


def archive_key(identifier: str) -> str:
    return str(UUID(identifier))


def archive_folder(outputs: Path, identifier: str) -> Path:
    key = UUID(identifier)
    for name in dict.fromkeys((identifier, str(key), key.hex)):
        folder = outputs / name
        if folder.is_dir() and not folder.is_symlink():
            return folder
    return outputs / identifier


def archived_formats(folder: Path) -> list[str]:
    if folder.is_symlink():
        return []
    return [ext for ext, name in FORMATS.items()
            if (folder / name).is_file() and not (folder / name).is_symlink()]


def load_inventory(root: Path) -> dict[str, dict[str, Any]]:
    try:
        payload = json.loads((root / INVENTORY_PATH).read_text())
        entries = payload.get("reports", {})
        if payload.get("schema_version") == 1 and isinstance(entries, dict):
            return entries
    except (OSError, ValueError, AttributeError):
        return {}
    return {}


def assess_archive(folder: Path, *, benchmark: dict[str, str] | None = None) -> dict[str, Any]:
    """Label current files without changing their contents or claiming validation."""
    available = archived_formats(folder)
    reasons: list[str] = [f"missing_{ext}" for ext in FORMATS if ext not in available]
    report: dict[str, Any] = {}
    try:
        if "json" in available:
            report = json.loads((folder / FORMATS["json"]).read_text())
            if not isinstance(report, dict) or not isinstance(report.get("recording"), dict):
                raise ValueError("Invalid report metadata")
            if report.get("session_id") and UUID(report["session_id"]) != UUID(folder.name):
                reasons.append("session_id_mismatch")
    except (OSError, ValueError, TypeError):
        reasons.append("invalid_json")
        report = {}
    csv_count: int | None = None
    try:
        if "csv" in available:
            with (folder / FORMATS["csv"]).open(newline="") as fp:
                reader = csv.DictReader(fp)
                if not reader.fieldnames:
                    reasons.append("invalid_csv")
                else:
                    csv_count = sum(1 for _ in reader)
    except (OSError, ValueError, csv.Error):
        reasons.append("invalid_csv")
    try:
        if "pdf" in available:
            with (folder / FORMATS["pdf"]).open("rb") as fp:
                if fp.read(5) != b"%PDF-":
                    reasons.append("invalid_pdf")
                else:
                    fp.seek(max(0, fp.seek(0, os.SEEK_END)-64))
                    if not fp.read().rstrip().endswith(b"%%EOF"):
                        reasons.append("invalid_pdf")
    except OSError:
        reasons.append("invalid_pdf")
    recording = report.get("recording") or {}
    filename = recording.get("filename")
    summary = report.get("detection_summary") or {}
    expected = summary.get("analyzed_frames") if isinstance(summary, dict) else None
    if isinstance(expected, int) and csv_count is not None and expected != csv_count:
        reasons.append("observation_count_mismatch")
    if csv_count == 0 and (benchmark or (
        isinstance(filename, str) and not filename.startswith(("Live ", "rtsp://", "rtsps://"))
    )):
        reasons.append("empty_recorded_observations")
    if benchmark:
        if filename != benchmark["filename"]:
            reasons.append("source_attribution_mismatch")
        filename = benchmark["filename"]
    invalid = any(not reason.startswith("missing_") for reason in reasons)
    return {
        "status": "invalid" if invalid else "incomplete" if reasons else "historical",
        "report_available": bool(available),
        "formats": available,
        "reanalysis_required": bool(reasons),
        "reasons": reasons,
        "recording_filename": filename,
        "csv_observation_count": csv_count,
        **({"benchmark_result": benchmark["manifest"]} if benchmark else {}),
    }


def build_inventory(root: Path) -> dict[str, dict[str, Any]]:
    known: dict[str, dict[str, str]] = {}
    for filename in BENCHMARK_RESULTS:
        path = root / "private-data/external-testing/results" / filename
        if not path.is_file():
            continue
        for item in json.loads(path.read_text())["results"]:
            if item.get("session_id"):
                known[archive_key(item["session_id"])] = {"filename": item["filename"], "manifest": filename}
    outputs = root / "private-data/outputs"
    entries: dict[str, dict[str, Any]] = {}
    if outputs.is_dir():
        for folder in sorted(outputs.iterdir()):
            if not folder.is_dir() or folder.is_symlink():
                continue
            try:
                key = archive_key(folder.name)
            except ValueError:
                continue
            if key not in known and not any((folder / name).exists() for name in FORMATS.values()):
                continue
            entries[key] = assess_archive(folder, benchmark=known.get(key))
    for key in known.keys() - entries.keys():
        entries[key] = assess_archive(outputs / key, benchmark=known[key])
    dest = root / INVENTORY_PATH
    dest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest.parent, delete=False) as fp:
        temp = Path(fp.name)
        try:
            json.dump(dict(schema_version=1, generated_at=datetime.now(timezone.utc).isoformat(), reports=entries), fp, indent=2)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    return entries

#!/usr/bin/env python3
"""Run a resumable evaluation through the Studio recorded-video pipeline."""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
from importlib.metadata import version
import json
import logging
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from classpulse.monitor import Monitor
from classpulse.recording_authorization import open_private_file
from classpulse.recordings import BENCHMARK_DIRECTORIES, RecordingCatalog
from classpulse.repositories import StudioRepository

COLLECTION = Path("private-data/external-testing")
ARTIFACTS = ("report.json", "observations.csv", "report.pdf")
RESULTS_VERSION = 2
LOGGER = logging.getLogger(__name__)


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _collect_videos(root: Path) -> list[dict]:
    sources = {
        "mass_doe": ("Mass DOE", None, "Public Calibration Video"),
        "mit_ocw": ("MIT OCW 18.06SC", "https://ocw.mit.edu/courses/18-06sc-linear-algebra-fall-2011/", "CC BY-NC-SA 4.0"),
        "ouc": ("OUC-CGE", "https://doi.org/10.17605/OSF.IO/BRD2C", "OSF Non-Commercial"),
        "ev": ("EVENT-CLASS", "https://mx.gti.ssr.upm.es/data/event-class", "Research / Academic"),
    }
    videos = []
    for directory in BENCHMARK_DIRECTORIES:
        for path in sorted((root / COLLECTION / directory).glob("*.mp4")):
            key = Path(directory).name if directory.startswith("originals/") else path.name.split("_", 1)[0]
            if key not in sources:
                continue
            source, url, licence = sources[key]
            videos.append(dict(video_id=path.stem, filename=path.name, path=str(path.relative_to(root)),
                               source=source, source_url=url or f"https://youtu.be/{path.stem}", licence=licence))
    return videos


def _implementation_version() -> str:
    # Hash the executed source so committed and uncommitted implementations are both identifiable.
    files = sorted((ROOT / "classpulse").rglob("*.py")) + [Path(__file__).resolve()]
    dependencies = {name: version(name) for name in ("torch", "ultralytics", "opencv-python", "numpy")}
    return _digest({"source": {str(p.relative_to(ROOT)): _sha256(p) for p in files},
                    "python": list(sys.version_info[:3]), "dependencies": dependencies})


def _evaluation_identity(root, video, session, implementation):
    config = session.fusion.performance.configuration
    weights = {}
    for label, detector in (("teacher", session.fusion.primary), ("person", session.fusion.person)):
        spec = detector.spec
        actual = _sha256(spec.checkpoint)
        if actual != spec.sha256:
            raise ValueError(f"Registered {label} model checksum does not match its checkpoint")
        weights[label] = dict(sha256=actual, version=spec.version, identifier=spec.identifier,
                              backend=spec.backend, label=spec.label, task=spec.task, class_id=spec.class_id)
    annotation_root = root / COLLECTION / "annotations"
    annotations = sorted(annotation_root.glob(f"*/{video['video_id']}_annotation_template.json"))
    excluded = {"tracking", "backend_tracking", "role", "temporal_policy"}
    components = dict(
        video_sha256=video["sha256"],
        models=weights,
        inference_sha256=_digest({k: v for k, v in config.items() if k not in excluded}),
        tracking_sha256=_digest({k: config[k] for k in ("tracking", "backend_tracking", "tracking_association_iou")}),
        role_sha256=_digest(config["role"]),
        temporal_policy_version=_digest(config["temporal_policy"]),
        implementation_version=implementation,
        ground_truth_version=_digest({str(p.relative_to(annotation_root)): _sha256(p) for p in annotations})
        if annotations else None,
    )
    return {"key": _digest(components), **components}


def _validate_artifacts(root, repo, session_id, recording_id, source, identity, configuration, expected_count):
    folder = root / "private-data/outputs" / str(uuid.UUID(session_id))
    if repo.analysis_recording_id(session_id) != recording_id:
        raise ValueError("Analysis is not linked to the expected recording")
    count = repo.observation_count(session_id)
    if count <= 0 or count != expected_count:
        raise ValueError(f"Persisted observation count {count} does not match {expected_count} sampled frames")
    report = json.loads((folder / "report.json").read_text())
    if (report["session_id"] != session_id or report["recording"]["filename"] != source["filename"]
            or report["source_metadata"] != source or report["evaluation_identity"] != identity
            or _digest(report["model"]["configuration"]) != _digest(configuration)
            or report["model"]["sha256"] != identity["models"]["teacher"]["sha256"]
            or report["detection_summary"]["analyzed_frames"] != count):
        raise ValueError("Report metadata or observation count does not match the analysis")
    with (folder / "observations.csv").open(newline="") as stream:
        rows = csv.DictReader(stream)
        if not {"seq", "source_video_seconds"} <= set(rows.fieldnames or ()) or sum(1 for _ in rows) != count:
            raise ValueError("Observation CSV does not match the persisted observation count")
    with (folder / "report.pdf").open("rb") as stream:
        header = stream.read(5)
        stream.seek(max(0, stream.seek(0, os.SEEK_END) - 32))
        if header != b"%PDF-" or not stream.read().rstrip().endswith(b"%%EOF"):
            raise ValueError("Report PDF is incomplete")
    return {name: _sha256(folder / name) for name in ARTIFACTS}


def _can_resume(root, repo, row, recording_id, source, identity, configuration):
    try:
        if row["status"] != "completed" or row["evaluation_identity"] != identity:
            return False
        sid = row["session_id"]
        snapshot = repo.analysis_snapshot(sid)
        if (not snapshot or snapshot["lifecycle"] != "COMPLETED" or not snapshot["report_ready"]
                or snapshot["evaluation_identity"] != identity):
            return False
        return row["artifact_sha256"] == _validate_artifacts(
            root, repo, sid, recording_id, source, identity, configuration, row["sampled_frames"],
        )
    except (OSError, ValueError, TypeError, KeyError, csv.Error):
        return False


def _write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def run(root, videos, results_path, *, fps_preset, profile_id, device):
    if results_path.exists():
        saved = json.loads(results_path.read_text())
        if saved.get("schema_version") != RESULTS_VERSION:
            raise ValueError("Use a new results file to preserve the previous benchmark")
        results = saved["results"]
    else:
        results = []
    completed = {r["evaluation_identity"]["key"]: r for r in results if r["status"] == "completed"}
    repo, catalog, monitor = StudioRepository(), RecordingCatalog(root), Monitor(root)
    implementation = _implementation_version()
    interrupted = [r for r in results if r["status"] == "running"]
    for row in interrupted:
        row.update(status="interrupted", error="The previous process exited before recording a final result")
    if interrupted:
        _write_json(results_path, dict(schema_version=RESULTS_VERSION, count=len(results), results=results))
    failed = 0
    seen = set()
    for video in videos:
        row = dict(video)
        try:
            path = root / video["path"]
            with open_private_file(root, path) as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            if checksum in seen:
                continue
            recording = catalog.register_benchmark(path, checksum)
            recording_id = recording["id"]
            source = {k: video[k] for k in ("filename", "source", "source_url", "licence")}
            source.update(sha256=checksum, recording_id=recording_id)
            row.update(sha256=checksum, recording_id=recording_id, duration_seconds=recording["duration"])
            session, frames = monitor.prepare_recorded_session(
                recording_id, room=f"Benchmark ({video['source']})", mode="benchmark",
                profile_id=profile_id, device=device, fps_preset=fps_preset, source_metadata=source, preview=False,
            )
            identity = _evaluation_identity(root, row, session, implementation)
            config = session.fusion.performance.configuration
            row.update(evaluation_identity=identity, configuration=config)
            previous = completed.get(identity["key"])
            if previous and _can_resume(root, repo, previous, recording_id, source, identity, config):
                seen.add(checksum)
                print(f"Reused validated artifacts for {video['filename']}", flush=True)
                continue

            session.metadata["evaluation_identity"] = identity
            stats = {"sampled": 0, "supported": 0}

            def collect(_packet, observation, _duration):
                stats["sampled"] += 1
                stats["supported"] += int(observation["role_confirmed"])

            def validate():
                if session.fusion.secondary_error:
                    raise ValueError(f"Generic-person detector failed: {session.fusion.secondary_error}")
                if session.source_end is None or session.policy.duration - session.source_end > 1 / config["native_source_fps"] + 1e-6:
                    raise ValueError("Decoded video ended before its validated duration")
                row["artifact_sha256"] = _validate_artifacts(
                    root, repo, session.id, recording_id, source, identity, config, stats["sampled"],
                )

            session.on_frame = collect
            monitor.register_recorded_session(session)
            row["session_id"] = session.id
            # Save the attempt before inference so interruption can be diagnosed on restart.
            row["status"] = "running"
            results.append(row)
            _write_json(results_path, dict(schema_version=RESULTS_VERSION, count=len(results), results=results))
            monitor.execute(session, frames, validate_report=validate)
            if not session.snapshot.get("report_ready"):
                raise ValueError(session.snapshot.get("report_error") or f"Session ended in {session.phase.value}")
            perf = session.snapshot["performance"]
            inference_ms = perf["neural_inference_latency_ms"]
            row.update(status="completed", sampled_frames=stats["sampled"], teacher_yes_frames=stats["supported"],
                       predicted_presence_pct=100 * stats["supported"] / stats["sampled"],
                       requested_observation_fps=config["requested_sampling_fps"],
                       effective_observation_fps=config["effective_observation_fps"],
                       pipeline_processing_fps=perf["effective_processing_fps"],
                       neural_inference_latency_ms=inference_ms,
                       neural_inference_frames_per_second=1000 * stats["sampled"] / inference_ms if inference_ms else None,
                       actual_devices=perf["actual_devices"])
            seen.add(checksum)
            print(f"Completed {video['filename']}: {stats['sampled']} persisted observations, session {session.id}", flush=True)
        except Exception as exc:
            failed += 1
            row.update(status="failed", error=str(exc))
            if "session_id" not in row:
                results.append(row)
            LOGGER.exception("Benchmark failed for %s", video["filename"])
        _write_json(results_path, dict(schema_version=RESULTS_VERSION, count=len(results), results=results))
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="hybrid_g3")
    parser.add_argument("--fps", default="5", choices=("5", "10", "15", "30", "adaptive"))
    parser.add_argument("--device", choices=("cpu", "mps"))
    parser.add_argument("--video", action="append", help="Select a collection filename. Repeat for multiple videos.")
    parser.add_argument("--confirm-authorized", action="store_true", help="Confirm local analysis permission for every selected recording.")
    parser.add_argument("--results-file", type=Path, default=COLLECTION / "results/36_video_benchmark_persistent.json")
    args = parser.parse_args()
    if not args.confirm_authorized:
        parser.error("Confirm permission for the selected recordings with --confirm-authorized")
    if Monitor.recorded_baseline(ROOT, args.profile)[0].identifier != args.profile:
        parser.error(f"Unknown profile: {args.profile}")
    videos = _collect_videos(ROOT)
    if args.video:
        missing = set(args.video) - {item["filename"] for item in videos}
        if missing:
            parser.error(f"Collection files not found: {', '.join(sorted(missing))}")
        videos = [item for item in videos if item["filename"] in args.video]
    if not videos:
        parser.error("No recordings found in the benchmark collection")
    results_path = ROOT / args.results_file
    results_path.parent.mkdir(parents=True, exist_ok=True)
    with results_path.with_suffix(results_path.suffix + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("This results file is already in use by a benchmark process")
        raise SystemExit(bool(run(ROOT, videos, results_path, fps_preset=args.fps,
                                  profile_id=args.profile, device=args.device)))


if __name__ == "__main__":
    main()

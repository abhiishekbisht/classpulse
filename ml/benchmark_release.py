"""Current-release Package D end-to-end 30-minute generated-video benchmark.

Runs inside an isolated temporary workspace using only generated H.264 video
fixtures and the registered E02 checkpoint (never touches private footage or
active dashboard locks). Explicitly separates source sampling rate (2.0 FPS)
from measured wall-clock throughput, cold vs warm latency, and memory delta.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import cv2
from fastapi.testclient import TestClient
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _generate_h264_clip(path: Path, seconds: int, fps: int = 2, width: int = 640, height: int = 480) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None  # Popen creates the pipe requested above.
    base = np.full((height, width, 3), (26, 36, 42), dtype=np.uint8)
    for gx in range(0, width, 80):
        cv2.line(base, (gx, 0), (gx, height), (40, 54, 62), 1)
    total_frames = int(seconds * fps)
    try:
        for i in range(total_frames):
            frame = base.copy()
            cv2.putText(
                frame,
                f"CLASSPULSE D1 BENCH t={i / fps:07.2f}s f={i}",
                (16, 32),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (210, 224, 232),
                1,
                cv2.LINE_AA,
            )
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret}")
    except Exception:
        proc.kill()
        proc.wait()
        raise


def _authorize_generated_lecture(root: Path, recording: dict, mp4_path: Path) -> None:
    folder = root / "private-data" / "recording-authorizations"
    evidence = folder / "evidence" / "bench-receipt.txt"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_bytes(b"ClassPulse D1 isolated generated benchmark fixture.")
    sha = hashlib.sha256(mp4_path.read_bytes()).hexdigest()
    now = datetime.now(timezone.utc)
    grant = {
        "recording_id": recording["id"],
        "recording_sha256": sha,
        "permission_verified": True,
        "reviewed_by": "benchmark-release",
        "institution": "ClassPulse-Generated-Benchmark",
        "recording_kind": "lecture",
        "purposes": ["media_validation", "local_playback", "lecture_analysis"],
        "valid_from": (now - timedelta(hours=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "evidence_file": evidence.name,
        "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
    }
    (folder / f"{recording['id']}.json").write_text(json.dumps(grant))


def run_benchmark(*, workload_seconds: int = 1800, cpu_seconds: int = 120) -> dict:
    from classpulse import infer, registry, server
    from classpulse.auth import AuthContext, require_admin
    from classpulse.detection_store import DetectionStore
    from classpulse.detectors import Frame
    from classpulse.ledger import Ledger
    from classpulse.models import AdminSession, AdminUser
    from classpulse.monitor import Monitor
    from classpulse.occurrences import save_rows
    from classpulse.recordings import RecordingCatalog
    from classpulse.timebase import PacedFrameIterator

    out_dir = REPO_ROOT / "artifacts" / "research" / "D1_release_benchmark"
    out_dir.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory() as tmpdir:
        root = Path(tmpdir).resolve()
        shutil.copytree(REPO_ROOT / "configs", root / "configs")
        pt_src = REPO_ROOT / "artifacts" / "models" / "trained" / "teacher_yolo11n_E02.pt"
        pt_dst = root / "artifacts" / "models" / "trained" / "teacher_yolo11n_E02.pt"
        pt_dst.parent.mkdir(parents=True, exist_ok=True)
        os.link(pt_src, pt_dst)

        full_clip = root / "private-data" / "recordings" / "bench_30m.mp4"
        cpu_clip = root / "private-data" / "recordings" / "bench_cpu.mp4"
        t_gen = perf_counter()
        _generate_h264_clip(full_clip, workload_seconds, fps=2)
        _generate_h264_clip(cpu_clip, cpu_seconds, fps=2)
        gen_seconds = perf_counter() - t_gen

        catalog = RecordingCatalog(root)
        ledger = Ledger(catalog.runtime / "reports.sqlite3")
        monitor = Monitor(root)

        rec_mps, _ = catalog.add(full_clip.resolve(), "discovered", hashlib.sha256(full_clip.read_bytes()).hexdigest())
        rec_cpu, _ = catalog.add(cpu_clip.resolve(), "discovered", hashlib.sha256(cpu_clip.read_bytes()).hexdigest())
        _authorize_generated_lecture(root, rec_mps, full_clip)
        _authorize_generated_lecture(root, rec_cpu, cpu_clip)
        catalog.validate(rec_mps["id"])
        catalog.validate(rec_cpu["id"])

        save_rows(
            root,
            [
                {
                    "lecture_id": "D1-BENCH-MPS",
                    "date": "2026-12-08",
                    "timezone": "Asia/Kolkata",
                    "period": "1",
                    "room": "Bench-Room-1",
                    "classroom_id": "Bench-Room-1",
                    "teacher": "Benchmark Fixture",
                    "subject": "Release Benchmark MPS",
                    "monitoring_mode": "recorded_neural",
                    "start": "09:00",
                    "end": "09:30",
                    "source": rec_mps["id"],
                    "capture_offset_seconds": 0,
                },
                {
                    "lecture_id": "D1-BENCH-CPU",
                    "date": "2026-12-08",
                    "timezone": "Asia/Kolkata",
                    "period": "2",
                    "room": "Bench-Room-1",
                    "classroom_id": "Bench-Room-1",
                    "teacher": "Benchmark Fixture",
                    "subject": "Release Benchmark CPU",
                    "monitoring_mode": "recorded_neural",
                    "start": "10:00",
                    "end": "10:02" if cpu_seconds == 120 else "10:30",
                    "source": rec_cpu["id"],
                    "capture_offset_seconds": 0,
                },
            ],
        )

        def run_http_leg(recording_id: str | None, device: str) -> dict:
            if recording_id is None:
                raise RuntimeError("Benchmark recording was not registered.")
            t_start = perf_counter()
            res = client.post(
                "/api/monitor",
                json={"recording_id": recording_id, "device": device},
            )
            if res.status_code != 202:
                raise RuntimeError(f"Benchmark start failed ({res.status_code}): {res.text}")
            sid = res.json()["session_id"]
            worker = monitor.worker
            if worker is None:
                raise RuntimeError("Benchmark start returned without a worker.")
            worker.join(timeout=600)
            wall_total = perf_counter() - t_start
            snap = client.get("/api/monitor").json()
            if snap.get("lifecycle") != "COMPLETED":
                raise RuntimeError(f"Session {sid} ended with {snap.get('lifecycle')}: {snap.get('error')}")
            det_res = client.get(f"/api/monitor/{sid}/detections", params={"t": min(120.0, snap.get("duration", 10.0) / 2)})
            det_count = det_res.json().get("total_indexed", 0)
            perf = snap["performance"]
            return {
                "session_id": sid,
                "requested_device": device,
                "actual_device": perf.get("actual_device"),
                "scheduled_seconds": snap.get("duration"),
                "frames_processed": perf.get("frames_processed"),
                "recent_frames_in_memory": len(snap.get("recent_frames") or []),
                "disk_indexed_detections": det_count,
                "mid_seek_query_ok": det_res.status_code == 200 and det_res.json().get("frame") is not None,
                "source_sampling_fps": perf.get("source_sampling_fps"),
                "wall_clock_seconds": round(wall_total, 3),
                "recorder_wall_seconds": round(perf.get("wall_clock_seconds") or 0.0, 3),
                "wall_clock_fps": round(perf.get("wall_clock_fps") or 0.0, 3),
                "realtime_factor": round(perf.get("realtime_factor") or 0.0, 3),
                "model_initialization_ms": round(perf.get("model_initialization_latency_ms") or 0.0, 2),
                "cold_first_frame_total_ms": round(perf.get("cold_first_frame_total_ms") or 0.0, 2),
                "warm_p50_total_ms": round(perf.get("warm_p50_total_ms") or 0.0, 2),
                "warm_p95_total_ms": round(perf.get("warm_p95_total_ms") or 0.0, 2),
                "p95_total_latency_ms": round(perf.get("p95_total_latency_ms") or 0.0, 2),
                "event_to_screen_p95_ms": round(perf.get("event_to_screen_p95_ms") or 0.0, 2),
                "peak_rss_mib": round((perf.get("peak_process_memory_bytes") or 0) / 1048576.0, 2),
                "rss_delta_mib": round((perf.get("rss_delta_bytes") or 0) / 1048576.0, 2),
                "sqlite_reports": len(ledger.current(sid)),
            }

        with (
            patch.object(server, "ROOT", root),
            patch.object(registry, "ROOT", root),
            patch.object(infer, "ROOT", root),
            patch.object(server, "monitor", monitor),
            patch.object(server, "MIN_FREE_BYTES", 0),
        ):
            with TestClient(server.app) as client:
                user = AdminUser(
                    id=99999,
                    admin_id="benchmark-admin",
                    display_name="Benchmark Admin",
                    role="super_admin",
                    password_hash="not-used-in-benchmark",
                    is_active=True,
                    must_change_password=False,
                    mfa_enabled=True,
                )
                session = AdminSession(
                    id="benchmark-session",
                    admin_user_id=99999,
                    token_hash="benchmark-hash",
                    csrf_token="benchmark-csrf",
                    mfa_verified=True,
                )
                ctx = AuthContext(user=user, session=session)
                server.app.dependency_overrides[require_admin] = lambda: ctx
                try:
                    mps_res = run_http_leg(rec_mps["id"], "mps")
                    cpu_res = run_http_leg(rec_cpu["id"], "cpu")
                finally:
                    server.app.dependency_overrides.pop(require_admin, None)

        # Paced 1.0x backpressure verification over 6 frames (2.5s @ 2 FPS).
        paced_img = np.zeros((96, 160, 3), dtype=np.uint8)
        paced_it = PacedFrameIterator((Frame(i, i * 0.5, paced_img) for i in range(6)), pace_factor=1.0)
        t_paced = perf_counter()
        emitted = list(paced_it)
        paced_wall = perf_counter() - t_paced

    summary = {
        "benchmark_id": "D1_release_benchmark",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "workload": f"{workload_seconds}s generated H.264 640x480 @ 2 FPS",
        "fixture_generation_seconds": round(gen_seconds, 2),
        "mps": mps_res,
        "cpu_comparison": cpu_res,
        "paced_replay_check": {
            "source_span_seconds": 2.5,
            "wall_clock_seconds": round(paced_wall, 3),
            "emitted_frames": len(emitted),
            "queue_wait_ms": round(paced_it.queue_wait_ms, 2),
            "backpressure_dropped_frames": paced_it.dropped_frames,
        },
        "limitations": [
            "Generated blank-scene H.264 workload measures real decode, E02 forward pass, SQLite disk indexing, ledger persistence, and process memory stability — NOT classroom detection accuracy.",
            "Historical M6 benchmark files in artifacts/research/M6/ remain immutable.",
        ],
    }
    (out_dir / "benchmark_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    md = [
        "# ClassPulse AI — Current-Release 30-Minute Benchmark (Package D1)",
        "",
        f"- **Generated UTC:** `{summary['generated_at_utc']}`",
        f"- **Workload:** `{summary['workload']}` (unmodified `teacher_yolo11n_E02_recovered_v1`)",
        "",
        "## Sustained MPS vs CPU Comparison",
        "",
        "| Metric | Full 30m MPS Run | CPU Comparison Leg |",
        "|---|---:|---:|",
        f"| Scheduled duration (s) | {mps_res['scheduled_seconds']} | {cpu_res['scheduled_seconds']} |",
        f"| Actual device | {mps_res['actual_device']} | {cpu_res['actual_device']} |",
        f"| Frames processed | {mps_res['frames_processed']} | {cpu_res['frames_processed']} |",
        f"| In-memory `recent_frames` (cap 60) | {mps_res['recent_frames_in_memory']} | {cpu_res['recent_frames_in_memory']} |",
        f"| Disk-indexed detections (`detections.sqlite3`) | {mps_res['disk_indexed_detections']} | {cpu_res['disk_indexed_detections']} |",
        f"| Source sampling rate (FPS) | {mps_res['source_sampling_fps']} | {cpu_res['source_sampling_fps']} |",
        f"| Actual wall-clock throughput (FPS) | {mps_res['wall_clock_fps']} | {cpu_res['wall_clock_fps']} |",
        f"| Realtime factor (source_s / wall_s) | {mps_res['realtime_factor']}x | {cpu_res['realtime_factor']}x |",
        f"| Total wall-clock elapsed (s) | {mps_res['wall_clock_seconds']} | {cpu_res['wall_clock_seconds']} |",
        f"| Cold first-frame latency (ms) | {mps_res['cold_first_frame_total_ms']} | {cpu_res['cold_first_frame_total_ms']} |",
        f"| Warm p50 / p95 latency (ms) | {mps_res['warm_p50_total_ms']} / {mps_res['warm_p95_total_ms']} | {cpu_res['warm_p50_total_ms']} / {cpu_res['warm_p95_total_ms']} |",
        f"| Publish/event-to-screen p95 (ms) | {mps_res['event_to_screen_p95_ms']} | {cpu_res['event_to_screen_p95_ms']} |",
        f"| Peak RSS (MiB) | {mps_res['peak_rss_mib']} | {cpu_res['peak_rss_mib']} |",
        f"| RSS delta during run (MiB) | {mps_res['rss_delta_mib']} | {cpu_res['rss_delta_mib']} |",
        "",
        f"Paced `1.0x` check: `2.5s` source span ran in `{summary['paced_replay_check']['wall_clock_seconds']}s` wall time (`queue_wait_ms={summary['paced_replay_check']['queue_wait_ms']}`, `dropped={summary['paced_replay_check']['backpressure_dropped_frames']}`).",
        "",
        "Historical M6 benchmark files remain untouched; generated frames do not measure field detection accuracy.",
    ]
    (out_dir / "benchmark_report.md").write_text("\n".join(md) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workload-seconds", type=int, default=1800)
    parser.add_argument("--cpu-seconds", type=int, default=120)
    args = parser.parse_args()
    result = run_benchmark(workload_seconds=args.workload_seconds, cpu_seconds=args.cpu_seconds)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

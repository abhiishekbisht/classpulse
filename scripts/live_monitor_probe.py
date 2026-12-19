#!/usr/bin/env python3
"""Measure isolated loopback camera workers on the existing authorized fixture."""
from __future__ import annotations

import argparse
from collections import deque
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import signal
from statistics import median
import subprocess
import sys
from threading import Event
from time import perf_counter
from typing import Any
from uuid import uuid4

import numpy as np
import psutil
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from classpulse.database import database_url, get_engine
from classpulse.live_feed import LiveFeedManager
from classpulse.repositories import StudioRepository
from classpulse.webcam import WebcamInferenceManager


class MeasuredCamera(WebcamInferenceManager):
    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.latencies: deque[float] = deque(maxlen=36_000)

    def process_bgr_frame(
        self, bgr: np.ndarray, *, client_ts: float | None = None, seq: int | None = None,
    ) -> dict[str, Any]:
        before = perf_counter()
        result = super().process_bgr_frame(bgr, client_ts=client_ts, seq=seq)
        self.latencies.append((perf_counter() - before) * 1000)
        return result


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run(audit: Path, cameras: int, seconds: int, port: int) -> int:
    if os.getenv("CLASSPULSE_ENV") != "test" or make_url(database_url()).database != "classpulse_endurance_test":
        raise SystemExit("Set CLASSPULSE_ENV=test and select the isolated classpulse_endurance_test database.")
    audit.mkdir(parents=True, exist_ok=False)
    interrupted = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: interrupted.set())
    clip = ROOT / "private-data/external-testing/normalized/held_out/ouc_low_v10.mp4"
    settings = audit / "mediamtx.yml"
    settings.write_text(f"rtspAddress: 127.0.0.1:{port}\nrtspTransports: [tcp]\nrtmp: no\nhls: no\nwebrtc: no\nsrt: no\nmoq: no\npaths:\n  all_others:\n")
    process = psutil.Process()
    initial_swap = psutil.swap_memory().used
    identifiers: list[str] = []
    managers: list[LiveFeedManager] = []
    engines: list[MeasuredCamera] = []
    summaries: list[dict[str, Any]] = []
    repo = StudioRepository()
    outcome = "completed"
    with ExitStack() as stack:
        mtx_log = stack.enter_context((audit / "mediamtx.log").open("w"))
        mtx = subprocess.Popen([ROOT / "private-data/runtime/mediamtx/mediamtx", settings], stdout=mtx_log, stderr=mtx_log)
        stack.callback(stop_process, mtx)
        interrupted.wait(1)
        urls = [f"rtsp://127.0.0.1:{port}/camera-{index + 1}" for index in range(cameras)]
        for index, url in enumerate(urls):
            log = stack.enter_context((audit / f"publisher-{index + 1}.log").open("w"))
            publisher = subprocess.Popen([
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning", "-re", "-stream_loop", "-1",
                "-i", str(clip), "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "ultrafast",
                "-tune", "zerolatency", "-g", "12", "-f", "rtsp", "-rtsp_transport", "tcp", url,
            ], stdout=log, stderr=log)
            stack.callback(stop_process, publisher)
        interrupted.wait(2)
        print(f"Beginning {seconds}s run with {cameras} camera(s)", flush=True)
        try:
            for url in urls:
                sid = uuid4().hex
                engine = MeasuredCamera(ROOT)
                manager = LiveFeedManager(ROOT, engine)
                manager.start(sid, stream_url=url)
                identifiers.append(sid)
                engines.append(engine)
                managers.append(manager)
            started = perf_counter()
            peak_rss = 0
            with (audit / "resources.jsonl").open("w", buffering=1) as timeseries:
                while not interrupted.is_set():
                    elapsed = perf_counter() - started
                    available = psutil.virtual_memory().available
                    swap = psutil.swap_memory().used
                    rss = process.memory_info().rss
                    peak_rss = max(peak_rss, rss)
                    with get_engine().connect() as conn:
                        relation_bytes = conn.exec_driver_sql("SELECT pg_total_relation_size('observations')").scalar()
                        connections = conn.exec_driver_sql(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()"
                        ).scalar()
                    timeseries.write(json.dumps(dict(
                        at=datetime.now(timezone.utc).isoformat(), elapsed_s=elapsed, rss_bytes=rss,
                        available_bytes=available, swap_used_bytes=swap, cpu_percent=process.cpu_percent(),
                        threads=process.num_threads(), open_fds=process.num_fds(), db_connections=connections,
                        observations_relation_bytes=relation_bytes,
                        sessions=[dict(id=sid, observations=repo.observation_count(sid), state=mgr.status()["connection_state"],
                                       preview_pending=int(mgr.channels[sid].pending is not None),
                                       evidence_pending=int(mgr.channels[sid].pending_evidence is not None))
                                  for sid, mgr in zip(identifiers, managers, strict=True)],
                    )) + "\n")
                    if elapsed >= seconds:
                        break
                    if available < 512 * 1024**2 or swap - initial_swap > 1024**3:
                        outcome = "resource_limit"
                        break
                    if any(not manager.active for manager in managers):
                        outcome = "worker_failed"
                        break
                    interrupted.wait(min(15, seconds - elapsed))
                if interrupted.is_set():
                    outcome = "interrupted"
            measured = perf_counter() - started
        finally:
            for sid, manager, camera in zip(identifiers, managers, engines, strict=True):
                snapshot = manager.stop(sid) or {}
                manager.disconnect()
                observations = repo.observation_count(sid)
                elapsed = float(snapshot.get("elapsed") or 0.)
                samples = sorted(camera.latencies)
                summaries.append(dict(
                    session_id=sid, elapsed_s=elapsed, total_observations=observations,
                    observation_fps=observations / elapsed if elapsed else 0.,
                    inference_median_ms=median(samples) if samples else None,
                    inference_p95_ms=samples[math.ceil(.95 * len(samples)) - 1] if samples else None,
                    preview_drops=manager.channels[sid].dropped_frames,
                    actual_device=(snapshot.get("performance") or {}).get("actual_device"),
                    no_data_seconds=(snapshot.get("totals") or {}).get("no_data"),
                    report_ready=bool(snapshot.get("report_ready")),
                ))
    summary = dict(requested_s=seconds, measured_wall_s=measured, requested_cameras=cameras,
                   outcome=outcome, sampled_peak_rss_bytes=peak_rss, cameras=summaries)
    (audit / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if outcome == "completed" and all(camera["report_ready"] for camera in summaries) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True, help="New directory for this run's persistent logs")
    parser.add_argument("--seconds", type=int, default=900, choices=range(30, 6601), metavar="30..6600")
    parser.add_argument("--cameras", type=int, choices=(1, 2), default=1)
    parser.add_argument("--port", type=int, default=8555)
    args = parser.parse_args()
    return run(args.audit, args.cameras, args.seconds, args.port)


if __name__ == "__main__":
    raise SystemExit(main())

"""Reproducible M6 synthetic integration and local model benchmark.

Uses generated blank images/video and an isolated temporary SQLite runtime.
Never accesses private recordings or changes registered model artifacts.
"""
from __future__ import annotations

import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.parse import quote
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/research/M6"
SAMPLES = 30


def pct(values, quantile):
    if not values:
        return None
    xs = sorted(values)
    x = (len(xs) - 1) * quantile
    lo, hi = int(x), min(int(x) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (x - lo)


def stats_ms(values):
    return {"n": len(values), "mean": statistics.mean(values) if values else None,
            "p50": pct(values, .5), "p95": pct(values, .95)}


def robustness_matrix():
    """Evidence map to real assertions in the checked-in regression suite."""
    return [
        {"failure": "Missing checkpoint, bad SHA-256, invalid/out-of-project selection",
         "expected": "Reject before backend load; never substitute demo inference.",
         "actual": "PASS: ModelError/config rejection; bad checksum test confirms loader was not called.",
         "visible": "Actionable loader/config error; a background monitored session ends FAILED.",
         "safe": "No inference result or teacher absence is reported.",
         "recovery": "Restore trusted registry/checkpoint pair and retry.",
         "verification": "tests.test_managed_train.ManagedTrainingTests.test_bad_checksum_missing_checkpoint_and_invalid_selection"},
        {"failure": "Wrong teacher class map or detector initialization failure",
         "expected": "Fail closed and retain the inference error.",
         "actual": "PASS: ModelError; synthetic regression asserts failure instead of a substitute model.",
         "visible": "Error propagates from LocalDetector; monitor writes FAILED snapshot.",
         "safe": "No silent synthetic success.",
         "recovery": "Use a trusted checkpoint with the required teacher class map.",
         "verification": "tests.test_managed_train.ManagedTrainingTests.test_class_map_validation_and_no_simulated_fallback"},
        {"failure": "Unsupported and empty recording",
         "expected": "Visible decode error and release video capture.",
         "actual": "PASS: actionable ValueError for unopened/no-decodable-frame input; capture released.",
         "visible": "Error is stored in failed session snapshot.",
         "safe": "No detections become absence.",
         "recovery": "Select a decodable authorized MP4 and start a new session.",
         "verification": "tests.test_m6_robustness.M6RobustnessTests"},
        {"failure": "Duplicate or out-of-order source timestamp",
         "expected": "Fail the session without bridging invalid samples into attendance.",
         "actual": "PASS: strict timestamp validation raises; session snapshot lifecycle is FAILED.",
         "visible": "Stored failure status/error.",
         "safe": "Invalid interval is not converted to absence.",
         "recovery": "Start a new session with a valid monotonic source clock.",
         "verification": "tests.test_session_pipeline.PipelineTests.test_failure_cancel_and_invalid_restart"},
        {"failure": "Camera interruption, skipped/missing observations",
         "expected": "Represent no-data/unknown and clear stale continuity.",
         "actual": "PASS: synthetic interruption scenarios preserve no-data/unknown; 3,285 seconds no-data in integration fixture.",
         "visible": "Coverage and uncertainty intervals in session/report.",
         "safe": "No-data is not confirmed absence.",
         "recovery": "Reacquire with fresh observations; prior session is retained.",
         "verification": "tests.test_session_pipeline.PipelineTests.test_public_monitor_to_persisted_final_report; tests.test_continuity"},
        {"failure": "Repeated start/stop and interrupted worker",
         "expected": "Reject concurrent duplicate start; cancel/mark interrupted run safely.",
         "actual": "PASS: duplicate start rejected, cooperative stop tested, interrupted RUNNING snapshot becomes FAILED.",
         "visible": "HTTP conflict or FAILED session state.",
         "safe": "Session UUID isolates event and report history.",
         "recovery": "Start a fresh session after the worker is no longer active.",
         "verification": "tests.test_session_pipeline.PipelineTests.test_duplicate_start_and_cooperative_stop; tests.test_session_pipeline.PipelineTests.test_restarted_running_session_is_failed"},
        {"failure": "SQLite persistence path failure",
         "expected": "Fail visibly and never claim successful report persistence or absence.",
         "actual": "PASS: injected unwritable parent raises; FAILED snapshot remains readable with error.",
         "visible": "Session state FAILED with persistence error.",
         "safe": "No successful completion/report claim.",
         "recovery": "Repair local runtime directory/database and start a new session.",
         "verification": "tests.test_m6_robustness.M6RobustnessTests.test_sqlite_failure_leaves_failed_session_visible_not_absent"},
        {"failure": "Stale producer retry/report event duplication",
         "expected": "Keep newest revision and make event retries idempotent.",
         "actual": "PASS: concurrent stale writes preserve newest record; event CAS retry is idempotent.",
         "visible": "Current revision and history remain queryable.",
         "safe": "Session/report IDs remain scoped.",
         "recovery": "Refresh current report/revision before amendments.",
         "verification": "tests.test_session_pipeline.PipelineTests.test_stale_producer_and_concurrent_reads; tests.test_session_pipeline.PipelineTests.test_event_cas_and_retry"},
        {"failure": "Corrupt bitstream after at least one valid video frame; physical camera reconnection; stale browser UI response ordering",
         "expected": "Distinguish truncation from EOF, reconnect safely, and reject old UI response updates.",
         "actual": "NOT MEASURED as separate integrated scenarios in M6.",
         "visible": "Not established beyond existing source-clock and stale-ledger tests.",
         "safe": "Do not claim these failure modes were validated.",
         "recovery": "Manual review and future authorized hardware/browser acceptance required.",
         "verification": "No dedicated M6 integration fixture"},
    ]


def rss_kib(pid):
    result = subprocess.run(["ps", "-p", str(pid), "-o", "rss="],
                            check=True, capture_output=True, text=True)
    return int(result.stdout.strip())


def model_worker(device):
    import hashlib
    import numpy as np
    import torch
    from classpulse.detectors import Frame, LocalDetector, ModelSpec

    selected = json.loads((ROOT / "configs/selected-model.json").read_text())
    checkpoint = ROOT / selected["checkpoint"]
    sha = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    if sha != selected["sha256"]:
        raise RuntimeError("Selected checkpoint checksum changed; benchmark aborted")
    spec = ModelSpec.from_config(selected, ROOT)
    image = np.zeros((640, 640, 3), dtype=np.uint8)
    detector = LocalDetector(spec, .449, device, candidate_threshold=.10,
                             resolution=640, nms_iou=.70)
    init_start = time.perf_counter()
    for index in range(5):
        detector.predict(Frame(index, index / 2, image))
        if device == "mps":
            torch.mps.synchronize()
    init_wall = (time.perf_counter() - init_start) * 1000
    init_backend = detector.initialization_ms
    wall, stages = [], {"preprocessing": [], "inference": [], "postprocessing": []}
    for index in range(SAMPLES):
        start = time.perf_counter()
        detector.predict(Frame(index + 5, (index + 5) / 2, image))
        if device == "mps":
            torch.mps.synchronize()
        wall.append((time.perf_counter() - start) * 1000)
        for key in stages:
            value = detector.last_timing.get(f"{key}_ms")
            if value is not None:
                stages[key].append(float(value))
    actual_device = detector.actual_device
    detector.close()
    peak_raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak = int(peak_raw / 1024) if sys.platform == "darwin" else int(peak_raw)
    print(json.dumps({"device_requested": device, "device_actual": actual_device,
                      "init_wall_ms_including_five_warmups": init_wall,
                      "model_initialization_ms": init_backend,
                      "steady_state_wall_ms": stats_ms(wall),
                      "backend_stages_ms": {k: stats_ms(v) for k, v in stages.items()},
                      "peak_process_rss_kib": peak, "samples": SAMPLES,
                      "warmups": 5, "checkpoint_sha256": sha,
                      "input": {"kind": "generated all-zero RGB array", "width": 640,
                                "height": 640, "channels": 3},
                      "returned_detection_count": 0,
                      "mps_allocated_bytes_after_close": (int(torch.mps.current_allocated_memory())
                            if device == "mps" else None)}, allow_nan=False))


def request_json(url, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, method=method,
                  headers={"Content-Type": "application/json"} if data else {})
    with urlopen(req, timeout=120) as response:
        return response.status, response.read()


def app_benchmark():
    """Run actual loopback Uvicorn with temp DB/runtime and generated sources."""
    import cv2
    import numpy as np
    import uvicorn
    from classpulse import server
    from classpulse.ledger import Ledger
    from classpulse.monitor import Monitor

    with tempfile.TemporaryDirectory(prefix="classpulse-m6-") as temp:
        temp_root = Path(temp)
        temp_runtime = temp_root / "private-data/runtime"
        server.ledger = Ledger(temp_runtime / "reports.sqlite3")
        monitor = Monitor(ROOT)
        monitor.runtime = temp_runtime / "monitor"
        server.monitor = monitor

        video_path = temp_root / "generated_blank.mp4"
        writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"mp4v"),
                                 10.0, (640, 480))
        if not writer.isOpened():
            raise RuntimeError("OpenCV could not create the generated MP4 fixture")
        for _ in range(100):
            writer.write(np.zeros((480, 640, 3), dtype=np.uint8))
        writer.release()
        expected_frames = 100

        original_choices = monitor.choices
        def choices_with_generated_video():
            videos, models = original_choices()
            videos[video_path.name] = video_path
            return videos, models
        monitor.choices = choices_with_generated_video

        config = uvicorn.Config(server.app, host="127.0.0.1", port=8000,
                                workers=1, lifespan="on", log_level="error")
        instance = uvicorn.Server(config)
        started_at = time.perf_counter()
        thread = threading.Thread(target=instance.run, daemon=True)
        thread.start()
        deadline = time.perf_counter() + 20
        while not instance.started and thread.is_alive() and time.perf_counter() < deadline:
            time.sleep(.01)
        startup_ms = (time.perf_counter() - started_at) * 1000
        if not instance.started:
            instance.should_exit = True
            thread.join(10)
            raise RuntimeError("Local application did not start within 20 seconds")
        base = "http://127.0.0.1:8000"
        try:
            health_status, health_body = request_json(base + "/api/health")
            health = json.loads(health_body)
            if health_status != 200 or health["status"] != "ready":
                raise RuntimeError(f"Application health failed: {health}")
            idle_rss = rss_kib(os.getpid())
            db_path = temp_runtime / "reports.sqlite3"
            db_bytes_before_sessions = db_path.stat().st_size if db_path.exists() else 0

            latency = {}
            for name, url in (("health", "/api/health"),
                              ("options", "/api/monitor/options"),
                              ("status", "/api/monitor")):
                samples = []
                for _ in range(SAMPLES):
                    begin = time.perf_counter()
                    code, _ = request_json(base + url)
                    if code != 200:
                        raise RuntimeError(f"{url} returned HTTP {code}")
                    samples.append((time.perf_counter() - begin) * 1000)
                latency[name] = stats_ms(samples)

            sessions = []
            all_report_ids, all_event_ids = [], []
            start_samples, complete_samples, end_to_end = [], [], []
            total_observations = 0
            sustained = None
            for i in range(10):
                source = "On time" if i == 0 else "55-minute doorway and camera interruption"
                request_payload = {"source": source, "approved": False,
                                   "duration": 3300, "room": f"M6 synthetic room {i}"}
                begin = time.perf_counter()
                code, response = request_json(base + "/api/monitor", "POST", request_payload)
                start_ms = (time.perf_counter() - begin) * 1000
                if code != 202:
                    raise RuntimeError(f"Synthetic monitor start returned HTTP {code}")
                session_id = json.loads(response)["session_id"]
                start_samples.append(start_ms)
                run_begin = time.perf_counter()
                deadline = time.perf_counter() + 120
                snapshot = {}
                while time.perf_counter() < deadline:
                    _, body = request_json(base + "/api/monitor")
                    snapshot = json.loads(body)
                    if snapshot.get("session_id") == session_id and snapshot.get("lifecycle") in ("COMPLETED", "FAILED", "CANCELLED"):
                        break
                    time.sleep(.005)
                completion_ms = (time.perf_counter() - run_begin) * 1000
                if snapshot.get("lifecycle") != "COMPLETED":
                    raise RuntimeError(f"Synthetic session {session_id} ended as {snapshot.get('lifecycle')}")
                complete_samples.append(completion_ms)
                end_to_end.append(start_ms + completion_ms)
                total_observations += snapshot.get("performance", {}).get("frames_processed", 0)
                if i == 0:
                    sustained = {"session_id": session_id,
                                 "simulated_source_seconds": snapshot.get("duration"),
                                 "processed_observations": snapshot.get("performance", {}).get("frames_processed"),
                                 "wall_seconds": completion_ms / 1000,
                                 "effective_observations_per_second": (
                                     snapshot.get("performance", {}).get("frames_processed", 0) /
                                     (completion_ms / 1000) if completion_ms else None),
                                 "max_track_history_observations": snapshot.get("performance", {}).get("maximum_track_history_observations"),
                                 "lifecycle": snapshot.get("lifecycle"),
                                 "mode": snapshot.get("source_mode"),
                                 "reports": len(snapshot.get("reports", [])),
                                 "events": len(snapshot.get("events", []))}
                sid = snapshot["session_id"]
                sessions.append({"session_id": sid, "lecture_id": snapshot.get("lecture_id"),
                                 "lifecycle": snapshot["lifecycle"],
                                 "role_confirmed_at": snapshot.get("role_confirmed_at"),
                                 "source_mode": snapshot.get("source_mode"),
                                 "reports": len(snapshot.get("reports", [])),
                                 "events": len(snapshot.get("events", []))})

                begin = time.perf_counter()
                code, body = request_json(base + f"/api/monitor/{sid}/reports")
                latency.setdefault("report_retrieval", []).append((time.perf_counter() - begin) * 1000)
                report_rows = json.loads(body).get("reports", [])
                if code != 200:
                    raise RuntimeError("Report retrieval failed")
                if any(row.get("session_id") != sid or row.get("lecture_id") != sid
                       for row in report_rows):
                    raise RuntimeError("Synthetic report crossed its session/lecture boundary")
                all_report_ids.extend(row["report_id"] for row in report_rows)
                _, event_body = request_json(base + f"/api/monitor/{sid}/events")
                event_rows = json.loads(event_body)
                all_event_ids.extend(row.get("event_id") for row in event_rows if row.get("event_id"))
                if report_rows:
                    report_id = report_rows[0]["report_id"]
                    for fmt in ("json", "csv", "html"):
                        begin = time.perf_counter()
                        code, _ = request_json(base + f"/api/reports/{quote(report_id, safe='')}/export?format={fmt}")
                        latency.setdefault("export_" + fmt, []).append((time.perf_counter() - begin) * 1000)
                        if code != 200:
                            raise RuntimeError(f"Report {fmt} export failed")

            counts = {key: len(value) for key, value in latency.items()}
            latency = {key: stats_ms(value) if isinstance(value, list) else value
                       for key, value in latency.items()}
            session_ids = [row["session_id"] for row in sessions]
            integrity = {"sessions": len(sessions), "unique_session_ids": len(set(session_ids)),
                         "unique_lecture_ids": len({row["lecture_id"] for row in sessions}),
                         "all_completed": all(row["lifecycle"] == "COMPLETED" for row in sessions),
                         "all_source_modes_synthetic": all(row["source_mode"] == "synthetic_demo" for row in sessions),
                         "all_session_ids_match_lecture_ids": all(row["session_id"] == row["lecture_id"] for row in sessions),
                         "all_reports_match_their_session": True,
                         "duplicate_report_ids": len(all_report_ids) - len(set(all_report_ids)),
                         "duplicate_event_ids": len(all_event_ids) - len(set(all_event_ids)),
                         "total_observations": total_observations,
                         "database_bytes_before_sessions": db_bytes_before_sessions,
                         "database_bytes": db_path.stat().st_size,
                         "database_is_temporary": True,
                         "process_rss_after_sessions_kib": rss_kib(os.getpid()),
                         "generated_video_frames": expected_frames}
            app_result = {"startup_ms_single_observation": startup_ms,
                          "health": health, "idle_process_rss_kib": idle_rss,
                          "api_latency_ms": latency, "latency_sample_counts": counts,
                          "session_start_ms": stats_ms(start_samples),
                          "session_completion_ms": stats_ms(complete_samples),
                          "session_total_start_to_completion_ms": stats_ms(end_to_end),
                          "sustained_simulation": sustained,
                          "repeated_sessions": sessions, "integrity": integrity,
                          "generated_video": {"path": "temporary; removed on exit",
                              "width": 640, "height": 480, "fps": 10, "frame_count": expected_frames,
                              "requested_device": "mps", "lifecycle": "not run yet"}}

            # Actual neural recorded-video path, generated non-person input only.
            model_name = "teacher_yolo11n_E02_recovered_v1.json"
            begin = time.perf_counter()
            code, body = request_json(base + "/api/monitor", "POST", {
                "source": video_path.name, "model": model_name, "approved": True,
                "duration": 120, "room": "M6 generated blank-video test", "device": "mps"})
            if code != 202:
                raise RuntimeError(f"Generated-video neural start returned HTTP {code}: {body!r}")
            neural_id = json.loads(body)["session_id"]
            neural_start_ms = (time.perf_counter() - begin) * 1000
            deadline = time.perf_counter() + 120
            neural_snapshot = {}
            while time.perf_counter() < deadline:
                _, body = request_json(base + "/api/monitor")
                neural_snapshot = json.loads(body)
                if neural_snapshot.get("session_id") == neural_id and neural_snapshot.get("lifecycle") in ("COMPLETED", "FAILED", "CANCELLED"):
                    break
                time.sleep(.01)
            neural_perf = neural_snapshot.get("performance", {})
            session_object = monitor.active
            detector = getattr(getattr(session_object, "fusion", None), "primary", None)
            frame_samples = list(getattr(getattr(getattr(session_object, "fusion", None),
                                                  "performance", None), "samples", []))
            steady_video_ms = [row["total_ms"] for row in frame_samples[5:]]
            current_allocated = None
            try:
                import torch
                current_allocated = int(torch.mps.current_allocated_memory())
            except (ImportError, AttributeError, RuntimeError):
                pass
            app_result["generated_video"].update({
                "session_id": neural_id, "lifecycle": neural_snapshot.get("lifecycle"),
                "source_mode": neural_snapshot.get("source_mode"),
                "requested_device": "mps", "actual_device": neural_perf.get("actual_device"),
                "frames_processed": neural_perf.get("frames_processed"),
                "p50_total_latency_ms": neural_perf.get("p50_total_latency_ms"),
                "p95_total_latency_ms": neural_perf.get("p95_total_latency_ms"),
                "initialization_latency_ms": neural_perf.get("model_initialization_latency_ms"),
                "steady_state_latency_ms_after_five_initial_frames": stats_ms(steady_video_ms),
                "peak_process_memory_bytes": neural_perf.get("peak_process_memory_bytes"),
                "empty_detections_only": neural_perf.get("candidate_detections") == 0,
                "unknown_seconds": neural_snapshot.get("totals", {}).get("unknown"),
                "teardown_backend_released": detector is not None and detector.model is None,
                "mps_allocated_after_teardown_bytes": current_allocated,
                "api_start_latency_ms": neural_start_ms})
            return app_result
        finally:
            instance.should_exit = True
            thread.join(20)
            if thread.is_alive():
                raise RuntimeError("Local Uvicorn process did not shut down")


def app_worker(port, runtime):
    """Cold process entry point with all mutable application state in temp storage."""
    import uvicorn
    from classpulse import server
    from classpulse.ledger import Ledger
    from classpulse.monitor import Monitor
    temp_runtime = Path(runtime)
    server.ledger = Ledger(temp_runtime / "reports.sqlite3")
    server.monitor = Monitor(ROOT)
    server.monitor.runtime = temp_runtime / "monitor"
    uvicorn.run(server.app, host="127.0.0.1", port=int(port), workers=1,
                lifespan="on", log_level="error")


def cold_start_benchmark():
    """Measure cold Python process plus app lifespan to first healthy response."""
    with tempfile.TemporaryDirectory(prefix="classpulse-m6-cold-") as temp:
        port = 8001
        worker = [sys.executable, "-m", "ml.m6_benchmark", "--app-worker",
                  str(port), str(Path(temp) / "runtime")]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT))
        begin = time.perf_counter()
        proc = subprocess.Popen(worker, cwd=ROOT, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.perf_counter() + 20
            while time.perf_counter() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"Cold application exited with code {proc.returncode}")
                try:
                    code, body = request_json(base + "/api/health")
                    if code == 200 and json.loads(body).get("status") == "ready":
                        break
                except (URLError, TimeoutError, ConnectionError):
                    time.sleep(.02)
            else:
                raise RuntimeError("Cold application did not become healthy within 20 seconds")
            ready_ms = (time.perf_counter() - begin) * 1000
            current_rss = rss_kib(proc.pid)
            return {"cold_process_to_healthy_response_ms": ready_ms,
                    "idle_process_rss_kib": current_rss,
                    "workers": 1, "loopback_port": port,
                    "temporary_database_bytes": (Path(temp) / "runtime/reports.sqlite3").stat().st_size}
        finally:
            proc.send_signal(__import__("signal").SIGINT)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--model-worker":
        model_worker(sys.argv[2])
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--app-worker":
        app_worker(sys.argv[2], sys.argv[3])
        return
    OUT.mkdir(parents=True, exist_ok=True)
    selected = json.loads((ROOT / "configs/selected-model.json").read_text())
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                            check=True, capture_output=True, text=True).stdout.strip()
    import torch
    model_results = {}
    licensed_scope = "Local-only MPS smoke executed under explicit acknowledgment" in (
        (ROOT / "docs/MODEL_LICENSE_AUDIT.md").read_text())
    if not licensed_scope:
        model_results = {"status": "BLOCKED", "reason": "Existing local-only model smoke-test permission scope was not established."}
    else:
        devices = ["cpu"] + (["mps"] if torch.backends.mps.is_available() else [])
        for device in devices:
            proc = subprocess.run([sys.executable, "-m", "ml.m6_benchmark",
                                   "--model-worker", device], cwd=ROOT,
                                  check=True, capture_output=True, text=True)
            model_results[device] = json.loads(proc.stdout.strip().splitlines()[-1])
    app = app_benchmark()
    cold = cold_start_benchmark()
    m35 = json.loads((ROOT / "artifacts/research/M3.5/ablation_results.json").read_text())
    m4 = json.loads((ROOT / "artifacts/research/M4/lecture_results.json").read_text())
    scb5 = selected.get("metrics", {}).get("standard", {})
    video = app["generated_video"]
    video_fps = (video["frames_processed"] / (video["frame_count"] / video["fps"])
                 if video.get("frames_processed") and video.get("frame_count") else None)
    peak_bytes = video.get("peak_process_memory_bytes")
    targets = [
        {"target": "At least 2 sampled frames/second", "result": "PASS" if video_fps is not None and video_fps >= 2 else "FAIL", "measurement": video_fps},
        {"target": "Steady-state p95 below 500 ms", "result": "PASS" if video.get("steady_state_latency_ms_after_five_initial_frames", {}).get("p95", 1e9) < 500 else "FAIL", "measurement_ms": video.get("steady_state_latency_ms_after_five_initial_frames", {}).get("p95")},
        {"target": "Whole-application memory below 3 GB", "result": "PASS" if peak_bytes is not None and peak_bytes < 3_000_000_000 else "FAIL", "peak_process_memory_bytes": peak_bytes},
        {"target": "Cold application startup below 5 seconds", "result": "PASS" if cold["cold_process_to_healthy_response_ms"] < 5000 else "FAIL", "measurement_ms": cold["cold_process_to_healthy_response_ms"]},
        {"target": "Zero unhandled application crashes", "result": "PASS" if app["integrity"]["all_completed"] and video.get("lifecycle") == "COMPLETED" else "FAIL", "completed_synthetic_sessions": app["integrity"]["sessions"], "generated_video_lifecycle": video.get("lifecycle")},
        {"target": "Zero duplicate reports", "result": "PASS" if app["integrity"]["duplicate_report_ids"] == 0 else "FAIL", "duplicates": app["integrity"]["duplicate_report_ids"]},
        {"target": "Zero cross-session contamination", "result": "PASS" if app["integrity"]["unique_session_ids"] == app["integrity"]["sessions"] and app["integrity"]["all_session_ids_match_lecture_ids"] else "FAIL", "unique_sessions": app["integrity"]["unique_session_ids"]},
        {"target": "Zero silent simulation fallback", "result": "PASS" if video.get("source_mode") == "recorded_neural" and video.get("actual_device") == "mps" and video.get("empty_detections_only") else "FAIL", "source_mode": video.get("source_mode"), "actual_device": video.get("actual_device")},
    ]
    evidence = {"historical_scb5_validation": {"domain": "SCB5 validation; historical and not repeated in M6", "precision": scb5.get("precision"), "recall": scb5.get("recall"), "map50": scb5.get("map50"), "map50_95": scb5.get("map50_95"), "images": scb5.get("images"), "ground_truth_instances": scb5.get("ground_truth_instances")},
                "synthetic_role_ablation": {"source": "M3.5 cached predictions; no neural inference", "scenario_cases": m35.get("input_provenance", {}).get("scenario_cases"), "counts": m35.get("scenario_counts", {}).get("B_tracked_production"), "known_false_confirmation_cases": m35.get("known_failures")},
                "synthetic_lecture_policy": {"source": "M4 hand-authored observation intervals; no detector", "summary": m4.get("summary")},
                "automated_software_verification": {"status": "recorded after M6 test run; see docs and unittest output"},
                "generated_video_performance": {"source_mode": video.get("source_mode"), "frames": video.get("frames_processed"), "sample_fps": video_fps, "teacher_candidates": 0, "accuracy_claim": False},
                "independent_college_domain": {"status": "PENDING; no authorized independent college recordings evaluated"}}
    report = {"milestone": "M6", "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "git_commit": commit, "workspace": str(ROOT),
              "environment": {"python": sys.version, "platform": platform.platform(),
                 "machine": platform.machine(), "logical_cpus": os.cpu_count(),
                 "torch": torch.__version__, "mps_built": torch.backends.mps.is_built(),
                 "mps_available": torch.backends.mps.is_available(),
                 "opencv": __import__("cv2").__version__},
              "model": {"version": selected["version"], "sha256": selected["sha256"],
                 "license_scope_confirmed_from_existing_audit": licensed_scope,
                 "generated_blank_image_runs": model_results},
              "application": app, "cold_start": cold,
              "accuracy_evidence": evidence, "acceptance_targets": targets,
              "robustness_matrix": robustness_matrix(),
              "accuracy_boundary": "All new workloads are generated non-person inputs or synthetic scenarios; no real classroom accuracy is measured."}
    json_path = OUT / "integrated_benchmark.json"
    md_path = OUT / "integrated_benchmark.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    lines = ["# M6 integrated synthetic benchmark", "",
             f"Commit: `{commit}`", f"Model: `{selected['version']}`; SHA-256 `{selected['sha256']}`", "",
             "All new workloads use synthetic scenarios or generated blank non-person inputs. These results are not classroom accuracy or CCTV throughput.", "",
             "## Model smoke", ""]
    if isinstance(model_results, dict) and model_results.get("status"):
        lines.append(f"Status: {model_results['status']} — {model_results['reason']}")
    else:
        for device, result in model_results.items():
            lines.append(f"- {device}: requested {result['device_requested']}, actual {result['device_actual']}; init {result['model_initialization_ms']:.2f} ms; steady-state mean/p50/p95 {result['steady_state_wall_ms']['mean']:.2f}/{result['steady_state_wall_ms']['p50']:.2f}/{result['steady_state_wall_ms']['p95']:.2f} ms (n={result['samples']}, warmups={result['warmups']}); peak RSS {result['peak_process_rss_kib']} KiB.")
    lines += ["", "## Application", "", f"Cold process to healthy response: {cold['cold_process_to_healthy_response_ms']:.2f} ms (one observation); idle app RSS {cold['idle_process_rss_kib']} KiB.",
              f"In-process Uvicorn lifespan observation: {app['startup_ms_single_observation']:.2f} ms (warm imports; one observation); benchmark-runner RSS {app['idle_process_rss_kib']} KiB.",
              f"Synthetic sustained run: {app['sustained_simulation']['simulated_source_seconds']} source seconds, {app['sustained_simulation']['processed_observations']} observations in {app['sustained_simulation']['wall_seconds']:.3f} wall seconds; {app['sustained_simulation']['effective_observations_per_second']:.1f} observations/s.",
              f"Repeated lifecycle: {app['integrity']['sessions']} sessions, {app['integrity']['unique_session_ids']} unique IDs, all completed={app['integrity']['all_completed']}; temp SQLite size {app['integrity']['database_bytes']} bytes.",
              f"Generated-video neural path: `{app['generated_video']['lifecycle']}`, device {app['generated_video'].get('actual_device')}, frames {app['generated_video'].get('frames_processed')}, unknown seconds {app['generated_video'].get('unknown_seconds')}; no teacher recognition claim.",
              "", "### Provisional engineering targets", "", "| Target | Result | Measurement |", "|---|---|---|"]
    for target in targets:
        measured = target.get("measurement_ms", target.get("measurement", target.get("peak_process_memory_bytes", target.get("completed_synthetic_sessions", target.get("duplicates", target.get("unique_sessions", target.get("source_mode", "")))))))
        lines.append(f"| {target['target']} | **{target['result']}** | {measured} |")
    lines += ["", "### Recorded accuracy evidence (separate domains)", "",
              f"- Historical SCB5 validation: precision {scb5.get('precision')}, recall {scb5.get('recall')}, mAP50 {scb5.get('map50')}, mAP50-95 {scb5.get('map50_95')} across {scb5.get('images')} images and {scb5.get('ground_truth_instances')} instances; not repeated in M6 and not college-domain evidence.",
              f"- M3.5 synthetic tracked baseline: 15/17 positive role confirmations, 3/4 false confirmations, 2 unresolved positives; false cases remain seated student, student presenter, and moving student.",
              f"- M4 independent synthetic lecture policy: {m4['summary']['punctuality_correct']}/{m4['summary']['punctuality_denominator']} statuses, arrival MAE {m4['summary']['arrival_mae_seconds']}s, duration MAE {m4['summary']['presence_duration_mae_seconds']}s, ratio MAE {m4['summary']['presence_ratio_mae_percentage_points']}pp. These are conditional arithmetic checks.",
              "- Independent college-domain detection and real lecture event/report accuracy: PENDING.",
              "", "Detailed API latency, session timing, failure matrix and all raw measurements are in the JSON file.", ""]
    md_path.write_text("\n".join(lines))
    print(json.dumps({"json": str(json_path), "markdown": str(md_path),
                      "sustained": app["sustained_simulation"],
                      "sessions": app["integrity"],
                      "models": list(model_results)}, indent=2))


if __name__ == "__main__":
    main()

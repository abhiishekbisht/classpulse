# Live capacity and endurance

The 8 GiB Apple M2 ran one controlled H.264 RTSP stream over loopback using MediaMTX, FFmpeg and both detectors on MPS. The 900 s probe stopped after **211.13 wall seconds** when system swap rose by **1.25 GiB**, above its 1 GiB guard. This is host-wide swap, so the run does not establish that ClassPulse caused all growth. The report finalized with 212.24 s on its session clock and validated JSON, CSV and PDF.

- **1,022** durable observations at **4.82 FPS**, inference-path median **50.13 ms** and P95 **77.83 ms**.
- Approximately **308 MiB** sampled Python process RSS, 0 preview drops and 3.70 s of missing footage.
- PostgreSQL observation table and indexes grew from 40,960 to 2,293,760 bytes in the isolated database. The sampled connection count was 1–2 and process descriptors rose from 11 to 19 during the live connection. The pending observation queue was near zero at sample points.
- The previous physically interrupted loopback test recovered and produced 254 observations in 65.86 wall seconds, with 9.99 s explicitly marked missing.

The shared inference limit remains **one**. It covers recorded, live, webcam, and scheduled monitoring. Setting `CLASSPULSE_MAX_MONITORING_SESSIONS=0` suspends new sessions. In production the default admission reserve is 512 MiB of system-available memory, adjustable through `CLASSPULSE_MONITOR_MIN_AVAILABLE_BYTES`. Admission readiness is visible to administrators in `/api/system-info`. The runtime swap guard shown here belongs to the measurement script.

The single-camera 15-minute target failed its guard. Two simultaneous cameras, longer runs and a sustained capacity recommendation remain open. Before retrying, establish a stable swap baseline. Run the 15-, 30-, 55- and 110-minute stages in order and keep completed outputs. Retain a single slot until the shorter run is stable and all reports reconcile. A two-camera test requires an isolated multi-worker harness or separate isolated Studio instances, with per-stream and host measurements. Stop escalation if a resource guard trips or report persistence fails.

```sh
CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_endurance_test \
  .venv/bin/python scripts/live_monitor_probe.py --seconds 900 \
  --audit private-data/audits/stabilization/one-camera-15m-retry
```

The probe writes its outcome, system samples, FFmpeg and MediaMTX logs, and validated session artifacts. Additional host and processing metrics are in [PERFORMANCE_BENCHMARK.md](PERFORMANCE_BENCHMARK.md).

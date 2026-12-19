# Stabilization performance benchmark

The detection baseline is Git `9b38daa`, using the registered E02 and YOLO11n weights, ByteTrack, and the `hybrid_g3` preset at 640 pixels, 5 requested FPS, and person cadence 1. The worktree weights matched registry SHA-256 values `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515` and `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`. The input manifest, detector registrations, and inference, role, association, and tracking configuration are in `configs/` at that checkpoint.

Cached genuine detector outputs and the [previous readiness comparisons](FINAL_ACCEPTANCE_REPORT.md) were retained. Day25 was identical at 326.9266 s direct and 20.0200 s inferred across the baseline and candidate replay. Mar31 moved from 253.2530 s direct and 17.6176 s inferred to 257.0568 s direct and 13.8138 s inferred. Combined presence remained 270.8706 s. The candidate withheld the first unconfirmed foreground acquisition and selected a later role track at 4.4044 s compared with 10.4104 s. Stabilization made no detection-rule or weight changes. The two clips lack independent reference labels for the task. The archived 35-recording benchmark contains 93,816 observations and validated artifacts. Pseudo-label outputs remain unreviewed, with their provenance preserved. SCB5 precision, recall and mAP apply to its validation split. See [MODEL_CARD.md](MODEL_CARD.md).

## Same-clip CPU and MPS comparison

Apple M2, macOS 27.0.1 arm64, 8 GiB unified memory, Python 3.11.18, PostgreSQL 17.12, FFmpeg 9.0.2, PyTorch 2.15.0, Ultralytics 8.4.230 and OpenCV 4.14.0.94. The authorized fixture was the 5.4667 s normalized `ouc_low_v10.mp4`, SHA-256 `d9f4db691496dc0990153b14861d9add27a3c34fb24e87469d289d522ebd8c47`. The isolated test database and profile were identical. Both requested detector devices matched the actual devices, and both sets validated their PDF, CSV and JSON.

| Measurement | CPU | MPS |
| --- | ---: | ---: |
| Persisted observations / teacher-positive samples | 26 / 4 | 26 / 4 |
| Source sampling FPS | 4.7104 | 4.7104 |
| Processing FPS, including startup | 7.48 | 7.87 |
| End-to-end run wall time | 3.476 s | 3.305 s |
| Cold first processed frame | 1,744.67 ms | 2,315.10 ms |
| Warm total median / P95 | 59.54 / 82.46 ms | 27.98 / 63.94 ms |
| Total neural inference time | 1,611.52 ms | 306.33 ms |
| Decode time | 84.08 ms | 78.14 ms |
| Tracking median / P95 | 0.512 / 1.546 ms | 0.447 / 1.074 ms |
| Role update median / P95 | 0.030 / 0.039 ms | 0.028 / 0.036 ms |
| Peak process RSS | 384.55 MiB | 609.95 MiB |
| Backpressure drops | 0 | 0 |

The two runs produced the same canonical totals. Direct 0.6000 s, inferred 3.0492 s, absent 0 s, uncertain 1.0246 s, and missing 0.7929 s. The timed sample is too short to establish sustained capacity. FFmpeg lists VideoToolbox support. The selected decode backend and hardware utilization were unmeasured. See [MULTI_CAMERA_CAPACITY.md](MULTI_CAMERA_CAPACITY.md) for the separate live measurement.

```sh
CLASSPULSE_ENV=test CLASSPULSE_DB_NAME=classpulse_endurance_test \
  .venv/bin/python scripts/run_36video_benchmark.py --video ouc_low_v10.mp4 \
  --profile hybrid_g3 --fps 5 --device mps --confirm-authorized \
  --results-file private-data/audits/stabilization/recorded-mps.json
```

Choose `cpu` with a separate output file for the other device. Reuse completed artifacts and their per-session performance snapshots. Detector replay logs and code are under `private-data/audits/final_readiness/`.

# Model efficiency — Studio 3.2

Actual local MPS smoke measurements on 10 source seconds of the existing approved MIT OCW `mit_a1.mp4` development clip (480 × 360, 29.97 source FPS). Results: `private-data/studio32/benchmarks/efficiency.json`; per-case JSON and annotated MP4 files are in the same ignored directory. No weights or production inference thresholds were changed.

| Input size / sampling | Frames | Pipeline s | Processing FPS | Mean / p95 frame ms | Mean neural ms | Preview p95 ms | Peak RSS MiB | Encode FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 416 / 5 | 50 | 4.393 | 11.38 | 87.04 / 60.37 | 11.27 | 0.20 | 553.5 | 857.55 |
| 640 / 5 | 50 | 2.782 | 17.97 | 55.45 / 73.92 | 12.03 | 0.20 | 553.5 | 1029.29 |
| 640 / 10 | 100 | 5.066 | 19.74 | 50.47 / 71.10 | 11.44 | 0.20 | 553.5 | 998.53 |
| 960 / 5 | 50 | 4.098 | 12.20 | 81.66 / 76.23 | 13.41 | 0.21 | 553.5 | 826.98 |

## Measurement scope

Decode → E02 + YOLO11n person detect → Ultralytics ByteTrack + TrackManager → Hybrid G temporal role inference → same-packet annotated JPEG render → local consuming thread serialization/deserialization → PostgreSQL bounded observation writes and final snapshot. The asynchronous renderer uses a one-packet overwrite queue and a one-result latest-frame channel. The local consumer measures post-JPEG production-to-consumer delay; render queue overwrites and skipped latest results are counted as dropped previews. All four final runs reported zero dropped previews. This rerun was performed after the browser analysis completed, with no other active neural worker. This measures **local transport**, not HTTP SSE network delay, Chrome image decode, browser paint, or an independently measured glass-to-glass latency. Those must not be inferred from this table. Analysis observations are persisted regardless of preview drops.

The 10-second output MP4 is encoded separately from the same persisted observations, with no second neural inference pass. Encoding FPS counts all encoded source frames. The JSON contains total inference latency, render time, consumer counts, dropped preview counts, full performance snapshot, source/wall real-time factor, memory-pressure output, and session ID.

Each case is a single short run, executed sequentially in one Python process. The first case includes cold model/runtime startup. Later cases benefit from loaded frameworks, Metal caches and allocator reuse. Peak RSS is the process cumulative high-water mark, so it is not an isolated per-case allocation measurement. Overall memory pressure is captured using native `memory_pressure` output in each JSON. Input media are low-resolution; these results do not predict throughput on a 1080p classroom recording or a long thermal workload.

Production remains **640px at 5 FPS**. These short measurements do not justify changing it. Requested inference sampling, source video FPS, processing throughput and preview delivery rate are distinct. The sampled 5 FPS cadence is actually about 4.995 FPS due to source-frame stride; 10 FPS is about 9.990 FPS.

## Engine identity

The final benchmark executes the integrated Studio 3.2 pipeline: E02 teacher detector, YOLO11n generic-person detector every sample, Ultralytics ByteTrack followed by session TrackManager, Hybrid G role profile, and actual MPS device. The first preliminary teacher-only benchmark was superseded by this integrated rerun; the table and saved JSON contain the integrated results.

## Descriptive observations (not accuracy)

| Size / sampling | Unresolved samples | Model-supported role samples | Candidate boxes | Unique predicted IDs |
|---|---:|---:|---:|---:|
| 416 / 5 | 39 | 11 | 22 | 4 |
| 640 / 5 | 41 | 9 | 23 | 7 |
| 640 / 10 | 73 | 27 | 45 | 9 |
| 960 / 5 | 49 | 1 | 22 | 10 |

Unique predicted IDs are not a ground-truth fragmentation score, and role support is unreviewed model evidence. No independent accuracy is inferred from these counts.

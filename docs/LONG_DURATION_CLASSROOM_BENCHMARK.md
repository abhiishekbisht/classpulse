# Long-Duration Classroom Benchmark & Sampling-Rate Investigation

**Checkpoint:** Continuing from `55b1bb6` on `main` (2026-12-19).

## 1. 5 FPS vs 10 FPS Temporal Isolation (`Day25`)

- **Experiment A (common cached detections, 100s `Day25` slice, upsampled `1x` vs `2x`):**
  - `1x (5 FPS)`: `present = 84.28s`, `inferred = 3.80s`, `unknown = 12.01s`.
  - `2x (10 FPS)`: `present = 84.28s`, `inferred = 3.80s`, `unknown = 12.01s`.
  - **Finding:** Identical to the hundredth of a second. The `121.72s` discrepancy between fresh `5 FPS` (`363.16s`) and fresh `10 FPS` (`241.44s`) neural inference is therefore **not** caused by `RoleIntelligence` or `PrimaryTeacherAssociation` frame-rate conversion; it originates from multi-person detection/tracking variability across intermediate real frames decoded at 10 FPS in a crowded 18-student classroom.
- **Recommendation:** Retain `5 FPS` as the default development/evaluation sampling profile on Apple M2 (`8 GB` RAM) — faster (`5.1x–5.3x` real-time) and substantially lower uncertainty under `track_buffer_seconds=2.5`.

## 2. External Dataset Acquisition Audit

- **PMC8853489 (UMT Lahore):** No public download link; raw CCTV footage restricted for privacy/ethical reasons (corresponding author request only).
- **MTBU-Bench:** Provides benchmark code/annotations; third-party raw video download permissions depend on source platforms.
- **Harvard Instructional Moves (Vimeo):** Publicly viewable, edited multicamera format with platform download restrictions; no download controls bypassed.
- **Authorized Local Long-Duration Classroom Collection (`private-data/external-testing/originals/mass_doe/`):**
  - `Nw4R3HwwiUY.mp4` (`35.9 min`, `94.8 MB`), `d7YA0Dd6Hn0.mp4` (`32.1 min`, `83.9 MB`), `HyDTdzEc6mA.mp4` (`27.7 min`, `65.9 MB`), `9KWX452cEvk.mp4` (`22.6 min`, `38.6 MB`), `t8t3axJytqI.mp4` (`20.3 min`, `52.4 MB`).

## 3. Fresh 35.9-Minute Classroom Benchmark (`Nw4R3HwwiUY.mp4`, 5 FPS, Hybrid G3)

Saved to `private-data/audits/long_classroom_Nw4R3HwwiUY_5fps.json`:

| Metric | Value |
| --- | ---: |
| Source duration | `2,154.12 s` (`35.9 min`) |
| Processed samples | `10,760` |
| Wall-clock time | `404.91 s` (`5.32x` real-time) |
| Peak process RSS | `413.6 MB` |
| Swap delta | `-261.5 MB` |
| Direct presence | `850.05 s` |
| Inferred / tracking-supported | `207.01 s` |
| Supported presence total | `1,057.06 s` |
| Unknown | `1,097.06 s` |
| Absent / No Data | `0.00 s` / `0.00 s` |
| First seen / Confirmed at | `3.6036 s` / `5.4054 s` |
| Provisional classroom priors | `true` |

*Note: Real-world teacher-role accuracy remains unverified without independent ground-truth labels. Supported presence ratio is reported as operational output, not accuracy.*

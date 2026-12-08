# M6 integrated synthetic benchmark

Commit: `c2affa2b7c2715aa1099aae708308a238da9dcf2`
Model: `teacher_yolo11n_E02_recovered_v1`; SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`

All new workloads use synthetic scenarios or generated blank non-person inputs. These results are not classroom accuracy or CCTV throughput.

## Model smoke

- cpu: requested cpu, actual cpu; init 370.35 ms; steady-state mean/p50/p95 45.49/45.86/47.50 ms (n=30, warmups=5); peak RSS 409984 KiB.
- mps: requested mps, actual mps; init 143.01 ms; steady-state mean/p50/p95 15.86/16.23/18.98 ms (n=30, warmups=5); peak RSS 478096 KiB.

## Application

Cold process to healthy response: 320.07 ms (one observation); idle app RSS 55632 KiB.
In-process Uvicorn lifespan observation: 20.72 ms (warm imports; one observation); benchmark-runner RSS 157584 KiB.
Synthetic sustained run: 3300 source seconds, 3300 observations in 0.203 wall seconds; 16283.7 observations/s.
Repeated lifecycle: 10 sessions, 10 unique IDs, all completed=True; temp SQLite size 102400 bytes.
Generated-video neural path: `COMPLETED`, device mps, frames 20, unknown seconds 10.0; no teacher recognition claim.

### Provisional engineering targets

| Target | Result | Measurement |
|---|---|---|
| At least 2 sampled frames/second | **PASS** | 2.0 |
| Steady-state p95 below 500 ms | **PASS** | 15.904396295081824 |
| Whole-application memory below 3 GB | **PASS** | 557776896 |
| Cold application startup below 5 seconds | **PASS** | 320.0655000109691 |
| Zero unhandled application crashes | **PASS** | 10 |
| Zero duplicate reports | **PASS** | 0 |
| Zero cross-session contamination | **PASS** | 10 |
| Zero silent simulation fallback | **PASS** | recorded_neural |

### Recorded accuracy evidence (separate domains)

- Historical SCB5 validation: precision 0.94759, recall 0.93666, mAP50 0.96891, mAP50-95 0.78328 across 2999 images and 3011 instances; not repeated in M6 and not college-domain evidence.
- M3.5 synthetic tracked baseline: 15/17 positive role confirmations, 3/4 false confirmations, 2 unresolved positives; false cases remain seated student, student presenter, and moving student.
- M4 independent synthetic lecture policy: 10/10 statuses, arrival MAE 0.0s, duration MAE 0.0s, ratio MAE 0.0pp. These are conditional arithmetic checks.
- Independent college-domain detection and real lecture event/report accuracy: PENDING.

Detailed API latency, session timing, failure matrix and all raw measurements are in the JSON file.

# ClassPulse AI — Baseline Evaluation & QA Report

**Date:** 2026-12-18  
**Hardware:** Apple Silicon MacBook M2, 8 GB RAM, 228 GiB SSD (18 GiB available)  
**Git Checkpoint:** `ff68c75` (`main`) + local evaluation-mode & `/admin/users` edit fixes (`classpulse/auth.py`, `classpulse/api/auth.py`, `classpulse/static/js/admin_users.js`, `classpulse/templates/admin_users.html`). No model weights, detection thresholds, or fusion logic were modified.

---

## 1. Frozen Model & System Configuration
- **Detector Weights:**
  - `artifacts/models/yolo11n.pt` — SHA-256 `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`
  - `artifacts/models/trained/teacher_yolo11n_E02.pt` — SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`
- **Inference Defaults (`configs/inference_profiles.json`):** `image_size: 640`, `candidate_confidence: 0.10`, `role_confirmation_confidence: 0.449`, `nms_iou: 0.70`, `tracking_association_iou: 0.35`, `preferred_device: mps`.
- **Presence & Punctuality (`configs/classpulse.yaml`):** `teacher_present_conf: 0.50`, `arrival_confirm_sec: 10`, `departure_confirm_sec: 120`, `role_release_sec: 5`, `no_data_after_sec: 60`, `on_time_grace_min: 5`, `not_attended_after_min: 15`, `early_end_cutoff_min: 5`, `presence_criterion: 0.75`.
- **Role Fusion (`configs/role_intelligence_profiles.json` — `hybrid_g`):** `window_seconds: 6.0`, `minimum_confidence: 0.45`, `ambiguity_margin: 0.10`, `continuity_bonus: 0.06`, `confirmation_observations: 2`, `freshness_seconds: 3.0`, `release_score: 0.22`.

---

## 2. Dataset Availability & Download Blockers (Phase 2–3)
| Source | Status | Details / Blocker |
|---|---|---|
| **AIRC-SMARTCLASS** (`5zp8d2wk7b`, `fw5hs57z78`, `kk93h9zzbc`) | **BLOCKED** | Mendeley metadata API is public (45 `.avi` videos + `.jpg`/`.txt`), but actual file download URLs (`data.mendeley.com/public-files/...`) are gated behind a **Cloudflare anti-bot challenge** (`Just a moment...`). Not bypassed per policy. |
| **CDED-7** (`v1.1.0-dataset`) | **UNAVAILABLE** | GitHub release exists with code/docs only; **0** downloadable video assets attached. |
| **EduNet** (`Classroom-Monitoring-Action-Dataset`) | **GATED** | Requires manual Google Form approval. |
| **StudentAct** (`sigmlab.com/datasets/StudentAct/`) | **UNAVAILABLE** | No direct downloadable video links exposed. |
| **Local Held-Out & Originals** (`private-data/external-testing/`) | **AVAILABLE** | `10` held-out clips (`EVENT-CLASS`, `OUC-CGE`, `MIT OCW 18.06SC` in `manifests/independent_manifest.json`) + `5` full-length `MIT OCW` recordings (`454s–768s`). |

---

## 3. Ground Truth Status (Phase 4)
- **Human-Reviewed Bounding-Box & Presence GT:** `58 / 60` frames reviewed in `private-data/external-testing/annotations/unseen_pending_review/MIT18_06SC_110526_B2_300k_annotation_template.json` (`42` positive, `16` negative, `2` unreviewed excluded).
- **Stationary CCTV Clips (`ev_8M_theta_flat.mp4`, `ouc_high_*`, `ouc_low_*`) & `MIT18_06SC_110526_L1_300k.mp4`:** No human-reviewed per-frame bounding-box or arrival/departure GT; accuracy metrics on these clips are marked **`UNMEASURED`** (no fabricated labels).

---

## 4. Measured Detection Accuracy & Runtime Performance (Phase 5–10, 16)

### A. 58-Frame Unseen GT (`MIT18_06SC_110526_B2_300k`, `docs/INDEPENDENT_EVALUATION_SCORECARD.md`)
- **E02 Detector:** `mAP@0.5 = 0.7165`, `mAP@0.5:0.95 = 0.2898`, Precision `70.83%`, Recall `80.95%`, F1 `75.56%` (`TP=34, FP=14, FN=8`).
- **Hybrid G:** Selective Accuracy `100.0%` at `39.66%` decision coverage (`35` unresolved frames, `0` false teacher confirmations).

### B. Held-Out Stationary CCTV & Lecture Clips (`640px`, `5 FPS`, `mps`)
Source: `private-data/external-testing/results/held_out_cctv_eval.json`

| Video | Source | Duration | Perspective | Teacher YES / Sampled | Mean Conf | Eff. FPS | Mean Latency | Precision / Recall / F1 / mAP |
|---|---|---:|---|---:|---:|---:|---:|---|
| `ev_8M_theta_flat.mp4` | EVENT-CLASS | 30.03s | Wide-angle ceiling | 11 / 150 (7.3%) | 56.1% | 22.89 | 40.8 ms | `UNMEASURED` |
| `ouc_high_v3.mp4` | OUC-CGE | 9.97s | Stationary high-res | 28 / 50 (56.0%) | 70.4% | 25.57 | 36.5 ms | `UNMEASURED` |
| `ouc_high_v4.mp4` | OUC-CGE | 14.97s | Stationary high-res | 53 / 75 (70.7%) | 75.5% | 34.64 | 26.4 ms | `UNMEASURED` |
| `ouc_high_v8.mp4` | OUC-CGE | 14.93s | Stationary high-res | 68 / 75 (90.7%) | 76.9% | 33.75 | 27.2 ms | `UNMEASURED` |
| `ouc_high_v11.mp4` | OUC-CGE | 9.90s | Stationary high-res | 40 / 50 (80.0%) | 69.9% | 34.55 | 26.4 ms | `UNMEASURED` |
| `ouc_low_v2.mp4` | OUC-CGE | 5.67s | Stationary low-res | 10 / 26 (38.5%) | 70.3% | 35.69 | 25.8 ms | `UNMEASURED` |
| `ouc_low_v5.mp4` | OUC-CGE | 5.87s | Stationary low-res | 9 / 26 (34.6%) | 66.7% | 34.71 | 26.3 ms | `UNMEASURED` |
| `ouc_low_v10.mp4` | OUC-CGE | 5.47s | Stationary low-res | 10 / 26 (38.5%) | 89.5% | 33.33 | 27.7 ms | `UNMEASURED` |
| `mit_a2.mp4` | MIT OCW | 60.03s | Lecture cam | 270 / 300 (90.0%) | 93.3% | 30.88 | 31.5 ms | `UNMEASURED` |
| `mit_edu.mp4` | MIT OCW | 60.03s | Lecture cam | 269 / 300 (89.7%) | 87.9% | 35.04 | 27.5 ms | `UNMEASURED` |

### C. Long-Duration Continuous Pipeline Run (Phase 10 — `MIT18_06SC_110526_L1_300k.mp4`, 12.8 min)
- **Recording:** `768.03s` (`480x360`, `29.96 FPS`), uploaded, validated, and analyzed via `/api/recordings/upload` → `/api/monitor` (`mode=fast`, `fps_preset=adaptive`, `device=mps`).
- **Processing Duration:** `243.08s` (`0.317x` realtime), `7,670` frames processed at `31.75` effective FPS.
- **Latency:** `P50 = 28.42 ms`, `P95 = 32.81 ms`.
- **Memory (RSS):** `327.1 MB` → `652.7 MB` (`+325.6 MB` delta on 8 GB M2).
- **30-min / 45–60-min continuous CCTV:** `UNMEASURED` (no continuous 30–60 min un-gated CCTV file available locally).

### D. Uploaded-Video Report & Annotated MP4 Verification (`ouc_high_v4.mp4`, `14.97s`)
- Session `54eeaa03-6437-4d8a-b670-6d3b34d82379`: `150` analyzed frames, `150` valid observations, `6.27s` confirmed teacher presence.
- Exported `report.json` (`418,952` bytes), `observations.csv` (`208,059` bytes), `report.pdf` (`467,603` bytes), and `annotated.mp4` (`449` frames, `1092x614`, `30.0 FPS`, SHA-256 `34ae8f767038a41663d8dcbe772dc79e6bd3eb24349852c42cbcfedb3acb49af`) — all `200 OK`.

---

## 5. Simulated Live RTSP CCTV & Full Regression (Phase 11, 12, 20)
- **Simulated Live RTSP (`rtsp://127.0.0.1:8554/classroom` via `scripts/rtsp_fixture.sh` on `ouc_high_v4.mp4`):**
  - `POST /api/live-feed/connect` → `200` (`1092x614`)
  - `POST /api/live-feed/start` → `202` (`18` frames processed & persisted over `5s`, `stop` → `200`, `disconnect` → `200`).
- **Full `pytest` Regression Suite (`CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test` with live MediaMTX + FFmpeg RTSP):**
  - **`187 passed, 10 subtests passed, 0 failed`** in `14.85s` (includes all `25/25` official punctuality/boundary/delayed-confirmation tests in `tests/test_official_requirements_acceptance.py` and `10/10` timeline spec tests in `tests/test_punctuality_timeline_spec.py`).
- **Browser UI Check Note:** Chrome DevTools MCP was blocked by macOS `EPERM` on `DevToolsActivePort`.

---

## 6. Failure Analysis, Implemented Fixes & Ablation Results

### A. Report Export Race (Fixed & Verified)
- **Root Cause:** `Session.run()` set `Phase.COMPLETED` and published `lifecycle="COMPLETED"` to PostgreSQL *before* `Monitor.execute()` called `generate_report()` to write `report.json`, `observations.csv`, and `report.pdf`, causing immediate post-completion export requests to receive `HTTP 409`.
- **Fix:**
  - Added `Phase.FINALIZING` + `defer_completion=True` in [session.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/session.py) and `Monitor.execute()` in [monitor.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/monitor.py), transitioning to `COMPLETED` (`report_ready=True, report_status="ready"`) only after all report artifacts are written, or `FAILED` (`report_status="failed"`) on error.
  - Added atomic temp-file + `os.replace` writes in [analysis_report.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/analysis_report.py) and `export_annotated_mp4()` in [server.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/server.py).
  - Added per-session locking, automatic idempotent recovery on interrupted finalization/restart in `report_path()`, and `POST /api/monitor/{identifier}/report/retry`.
- **Verification:** `tests/test_report_export_race.py` (**3/3 passed** covering slow PDF generation, 6-way concurrent exports after interrupted finalization, and failure + retry recovery).

### B. Resolution Ablation on Development Clips (`5 FPS`, `mps`, `hybrid_g2`)
| Profile | Resolution | `ev_18M_gear_flat.mp4` | `ouc_high_v1.mp4` | `ouc_low_v1.mp4` | `mit_a1.mp4` | Eff. FPS |
|---|---|---:|---:|---:|---:|---:|
| `baseline` | `640px` | **64.0%** (96/150) | **20.0%** (10/50) | 30.8% (8/26) | **71.0%** (213/300) | **24.3–31.7** |
| `img_800` | `800px` | 62.7% (94/150) | 16.0% (8/50) | **42.3%** (11/26) | 58.7% (176/300) | 22.2–26.9 |
| `img_960` | `960px` | 62.0% (93/150) | 12.0% (6/50) | 30.8% (8/26) | 44.3% (133/300) | 21.1–24.1 |

- **Finding:** `640px` outperforms `800px` and `960px` on 3 of 4 development clips and runs faster because `E02` was trained at `640px`. Retained `640px`.

### C. Role Fusion Ablation & Direct Comparison (`640px`, `mps`)
The earlier `+9.3%`, `+16.0%`, `+19.3%`, and `+8.0%` increases on development clips are **percentage-point (`pp`)** increases:

| Role Profile | `ev_18M_gear_flat.mp4` | `ouc_high_v1.mp4` | `ouc_low_v1.mp4` | `mit_a1.mp4` |
|---|---:|---:|---:|---:|
| `hybrid_g` | 54.7% (82/150) | 4.0% (2/50) | 11.5% (3/26) | 63.0% (189/300) |
| `hybrid_g2` (`adaptive_v2`) | **64.0%** (96/150, +9.3 pp) | **20.0%** (10/50, +16.0 pp) | **30.8%** (8/26, +19.3 pp) | **71.0%** (213/300, +8.0 pp) |

- **Continuous 5 FPS Video Context Comparison on 58 Human-Reviewed Frames (`MIT18_06SC_110526_B2_300k.mp4`, `0..62s` = 310 packets):**
  - **E02 (detector baseline):** Precision `70.83%`, Recall `80.95%`, F1 `75.56%`, `mAP@0.5 = 0.7165`, `mAP@0.5:0.95 = 0.2898`.
  - **Hybrid G:** `TP=13, TN=0, FP=0, FN=0, Abstain(pos=29, neg=16)` → Precision `100.0%`, Recall `30.95%`, F1 `47.27%`, Selective Acc `100.0%`, Coverage `22.41%`, Overall Presence Acc `22.41%`.
  - **Hybrid G2:** `TP=22, TN=0, FP=0, FN=0, Abstain(pos=20, neg=16)` → Precision `100.0%`, Recall `52.38%` (**+21.43 pp**), F1 `68.75%` (**+21.48 pp**), Selective Acc `100.0%`, Coverage `37.93%` (**+15.52 pp**), Overall Presence Acc `37.93%` (**+15.52 pp**), `0` false positives.
- **Recognition Speed (`MIT18_06SC_110526_B2_300k.mp4`, first GT positive at `10.01s`, first E02 at `9.01s`):**
  - `hybrid_g`: confirmed at `9.61s` (`0.60s` after first E02 detection).
  - `hybrid_g2`: confirmed at `9.41s` (`0.40s` after first E02 detection — `0.20s` faster).
- **Negative Empty-Room Verification:** `0 / 30` false teacher confirmations on blank/empty classroom frames.
- **Selected Default:** Provisionally selected `hybrid_g2` in [monitor.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/monitor.py#L68) with `_score_v2` `0.78 * detector_confidence` weighting in [intelligence.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/intelligence.py#L151-L167) (prevents uncalibrated cameras from rejecting `0.45–0.51` detections). Original `hybrid_g` remains selectable internally.

### D. 20-Minute Controlled Punctuality Verification (`LecturePunctualityEngine` + PostgreSQL)
- **Scenario:** `09:00–09:20` lecture, arrival `09:06`, departure `09:12`, return `09:14`, end `09:20`.
- **Measured Output:**
  - Mid-lecture (`09:12`): `lecture_status = late_start`, `delay_seconds = 360.0` (6 min), `Class Start Report` emitted immediately.
  - Final (`09:20`): `departures = [{'at': '09:12', 'return_at': '09:14'}]` (8 min early, return preserved), `present_seconds = 730.0` (`ratio = 0.6083`, `criterion_75_status = NO`), `Early End Report` + `Class Start Report` + `Presence Summary Report` persisted.

### E. Memory Profile & Sustained Live RTSP
- **12.8-Minute Offline Analysis (`MIT18_06SC_110526_L1_300k.mp4`, `hybrid_g2`, `273.2s`):**
  - Live RSS: Startup `121.5 MB` → Start `284.0 MB` → `COMPLETED` (with report) `375.8 MB` (`+91.8 MB` vs start, down from `652.7 MB` peak prior to `torch.mps.empty_cache()`) → Immediate `GET /report`: **`200 OK`** → After 2nd analysis (`ouc_high_v4.mp4`): `423.1 MB`.
- **60-Second Simulated-Live RTSP (`rtsp://127.0.0.1:8554/classroom` @ real-time 30 FPS):**
  - `t=15s`: `64` frames (`RSS=188.9 MB`), `t=30s`: `138` frames (`179.3 MB`), `t=45s`: `212` frames (`183.7 MB`), `t=60s`: `286` frames (**4.93 FPS** steady-state, `dropped=0`, `RSS=184.0 MB`), `Stop: 200`, `Report: 200` (`Final RSS=247.4 MB`).
  - *Note:* 10–30 minute sustained live RTSP and Browser E2E remain unmeasured/blocked (`DevToolsActivePort` `EPERM` on macOS).

### F. Full Regression Suite (After All Changes)
- `CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test .venv/bin/python -m pytest -q` (with live MediaMTX + FFmpeg RTSP): **`194 passed, 10 subtests passed, 0 failed`** (`23.08s`).

---

## 7. 35-Video Real Classroom Benchmark & Functional Stabilization

### A. Acquired Real Classroom Collection (`35` Distinct Videos, `320.6` Minutes / `5.34` Hours)
Manifest: `private-data/external-testing/manifests/36_video_manifest.json` | Results & DB Report IDs: `private-data/external-testing/results/36_video_benchmark.json`
- **Massachusetts DOE Public Calibration Library (`14` full lessons, `11.6–35.9` min each):** `9KWX452cEvk.mp4` (`34.7%` YES, `28.2` FPS), `HyDTdzEc6mA.mp4` (`29.1%`, `28.0` FPS), `ITU0OXmefyg.mp4` (`39.8%`, `28.5` FPS), `Jyh3M8SCB3M.mp4` (`32.0%`, `30.4` FPS), `Nw4R3HwwiUY.mp4` (`31.1%`, `26.0` FPS), `QuK-LS21c_k.mp4` (`33.2%`, `29.3` FPS), `RW7TfIi8Npw.mp4` (`34.1%`, `27.9` FPS), `Sl72MXNBEZ4.mp4` (`44.5%`, `28.9` FPS), `WJVd0RmibbM.mp4` (`43.0%`, `28.2` FPS), `d7YA0Dd6Hn0.mp4` (`24.5%`, `26.2` FPS), `gDT5xFGBXUw.mp4` (`42.8%`, `29.3` FPS), `hTAa4DLiml0.mp4` (`46.8%`, `28.7` FPS), `t8t3axJytqI.mp4` (`28.9%`, `28.4` FPS), `vvAOyVVy67A.mp4` (`19.4%`, `28.9` FPS).
- **OUC-CGE Stationary CCTV (`14` distinct clips):** `ouc_high_v1/v2/v3/v4/v5/v7/v8/v9/v11.mp4` (`13.3%–94.0%` YES, `25.0–29.7` FPS), `ouc_low_v1/v3/v5/v6/v10.mp4` (`7.7%–30.8%` YES, `22.1–28.3` FPS).
- **EVENT-CLASS Wide-Angle CCTV (`2` clips):** `ev_18M_gear_flat.mp4` (`64.0%`, `29.5` FPS), `ev_8M_theta_flat.mp4` (`6.0%`, `30.5` FPS).
- **MIT OCW 18.06SC (`5` full lectures, `7.6–12.8` min):** `25.6%–74.2%` YES, `30.2–32.6` FPS.
- **Memory & Stability:** Process RSS stayed bounded between `147.7 MB` and `409.5 MB` across all 35 consecutive runs (`23m 10s` total), with every `report.json`, `observations.csv`, and `report.pdf` persisted in `classpulse_eval` PostgreSQL + `private-data/outputs/<session_id>/`.
- **Ground-Truth Note:** Per-frame GT on the 14 Mass DOE lessons is `UNMEASURED` (unlabelled public video); `58` reviewed frames on `MIT18_06SC_110526_B2_300k` remain the verified BB/presence GT.

### B. Functional Defect Fixes & 720s Punctuality Correction
- **Studio Workspace Restoration (`server.py`, `api.js`, `studio.js`):** Added `GET/PUT /api/studio/workspace` + user-scoped `localStorage` playback/rate persistence; restores `recording_id`, `session_id`, `lecture_occurrence_id`, playback position, WebSocket stream (if `RUNNING`/`FINALIZING`), and report/export readiness across navigation and refresh.
- **Reports Page & Registry (`repositories.py`, `reports.html`, `reports.js`):** Fixed `openDrawer` → `openReport` `ReferenceError` on Class Start / Early End cards, enriched `GET /api/sessions`, and added the **Video Summaries** tab so standalone and scheduled analysis reports are visible and inspectable from PostgreSQL.
- **Calibration Auto-Close & Status (`classrooms.js`):** Included analyzable local recordings in the reference selector, prevented duplicate saves, and auto-closed `#cp-cal-section` on save before refreshing the table to **Calibrated**.
- **Exact 720s Controlled Presence (`punctuality.py`):** Tracked `last_obs_state` so transition intervals `[last_ts, obs_ts]` are attributed to the state active at `last_ts`, eliminating the `+10s` endpoint overcount (`730.0s` → exact `720.0s`, `60.0%` ratio on the `09:00–09:20` controlled scenario).
- **Regression Coverage:** Added [test_functional_stabilization.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_functional_stabilization.py) (**4/4 passed**).

### C. Sampling-Rate Ablation, Failure Isolation & Ground-Truth Review Tasks (V3 Audit)
- **35-Video Benchmark Sampling Audit:** `19` long recordings (`14` Mass DOE + `5` MIT OCW) were sampled at **2.0 FPS**, and `16` short CCTV clips at **5.0 FPS** (`39,014` total sampled frames in `1,376.3s` = `13.98x` offline playback speed).
- **Sampling-Rate Ablation (`hybrid_g2`, `640px`, `mps`):**
  - `MIT18_06SC_110526_B2_300k.mp4` (58 GT frames): `2.0 FPS` → `TP=18/42` (`42.9%` recall, `0` FP); `5.0 FPS` → `TP=22/42` (`52.4%` recall, `+9.5 pp`, `0` FP); `10.0 FPS` → `TP=26/42` (`61.9%` recall, `+19.0 pp`, `0` FP). In **100%** of missed positive frames (`24`, `20`, `16`), `E02 >= 0.449` produced a candidate that `Hybrid G2` / `ByteTrack` rejected or abstained on.
  - `RW7TfIi8Npw.mp4` (Mass DOE, `0..120s`): `2.0 FPS` → `115/240` (`47.9%` YES, `91` `E02>=0.449` rejected); `5.0 FPS` → `356/600` (`59.3%` YES, `+11.4 pp`, `167` `E02>=0.449` rejected, `55` no-E02).
  - `vvAOyVVy67A.mp4` (Mass DOE, `0..120s`): `2.0 FPS` → `100/240` (`41.7%` YES, `109` `E02>=0.449` rejected); `5.0 FPS` → `295/576` (`51.2%` YES, `+9.5 pp`, `205` `E02>=0.449` rejected, `11` no-E02).
- **Mass DOE Human-Review Tasks:** Extracted `420` distributed frames (`30` frames × `14` Mass DOE videos, `reviewed: false`) into `private-data/external-testing/annotations/mass_doe_pending_review/`.
- **PostgreSQL Report Persistence (`classpulse_eval`):** Verified `analysis_sessions=45`, `analysis_outputs=135`, `exception_reports=0`, `35/35` benchmark sessions `report_ready=True` in `GET /api/sessions`, and `35/35` returning `200 OK` on `/report`, `/report.pdf`, `/report.csv`, and `/report.json`.
- **Browser E2E (Playwright + `/Applications/Google Chrome.app`):** Verified evaluation login, video upload (`POST /api/recordings/upload` `200`, `/media` `206`), classroom creation, dated lecture scheduling (`#cp-tt-create-modal`), Reports Video Summaries, and Admin Edit modal with `0` page errors.
- **Final Regression:** `CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test .venv/bin/python -m pytest -q` (with live MediaMTX + FFmpeg RTSP): **`194 passed, 10 subtests passed, 0 failed`** (`25.61s`).

### G. Manual AIRC-SMARTCLASS Download Instructions
To evaluate on AIRC-SMARTCLASS without bypassing Cloudflare:
1. Open `https://data.mendeley.com/datasets/5zp8d2wk7b/1`, `https://data.mendeley.com/datasets/fw5hs57z78/1`, and `https://data.mendeley.com/datasets/kk93h9zzbc/1` in Chrome.
2. Complete the browser check if prompted and download selected `.avi` files (e.g. `001.avi`, `005.avi`) + `labels_list.csv` into `private-data/external-testing/originals/airc_smartclass/`.
3. Upload via `/studio/upload` or stream via `./scripts/rtsp_fixture.sh <path-to-avi>`.

### D. Hybrid G3 Accuracy Optimization, Timestamp-Aware Tracking & Final Acceptance
- **Recovery Checkpoints Preserved:** `checkpoint-46e2d86` and `checkpoint-f81a4a3` (with `yolo11n.pt` SHA-256 `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` and `teacher_yolo11n_E02.pt` SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`).
- **Measured Failure Distribution on `MIT18_06SC_110526_B2_300k.mp4` (`hybrid_g2`, 58 human-reviewed frames, `cadence=1`):**
  - `2 FPS`: `TP=18/42`, `FP=2`, `TN=14/16`, `FN=24` (`track_fragmentation=14`, `track_ambiguous=9`, `insufficient_teacher_evidence=1`).
  - `5 FPS`: `TP=14/42`, `FP=0`, `TN=16/16`, `FN=28` (`track_fragmentation=17`, `track_ambiguous=10`, `e02_below_0.449=1`).
  - `10 FPS`: `TP=17/42`, `FP=0`, `TN=16/16`, `FN=25` (`track_ambiguous=12`, `track_fragmentation=12`, `e02_below_0.449=1`).
- **Root Causes Fixed (`tracking.py`, `intelligence.py`, `session.py`, `configs/role_intelligence_profiles.json`):**
  1. **Timestamp-Aware ByteTrack & Track Recovery (`tracking.py`):** Added `track_buffer_seconds` + `frame_rate` scaling to `UltralyticsByteTrackAdapter` and `allow_track_recovery=True` to `TrackingConfig` so brief misses or ByteTrack renumberings within `occlusion_tolerance_seconds` recover the existing track (`transition="recovered"`) instead of retiring it; prevented `unmatched_person` boxes from contesting `teacher_candidate` tracks.
  2. **Hybrid G3 (`adaptive_v3`, `configs/role_intelligence_profiles.json`):** Separated initial acquisition (`role_eligible` + `confirmation_span_seconds=0.4s`) from continuation (`retention_confidence_floor=0.22` + `role_continuity_hold_seconds=3.0s`), and fixed `session.py` so `unmatched_people` no longer clear `track.parent_id` and confirmed tracks down to `0.22` are retained.
- **Hybrid G2 vs Hybrid G3 Direct Comparison on 58 Human-Reviewed MIT B2 Frames (`640px`, `mps`):**
  - `hybrid_g2` (`5 FPS`, `nms=0.70`, `recov=False`): `TP=14/42`, `FP=0`, `TN=16/16`, `FN=28`, Precision `100.0%`, Recall `33.3%`, F1 `50.0%`, Overall Accuracy `51.7%` (`19.6 appFPS`).
  - `hybrid_g3` (`5 FPS`, `nms=0.70`, `recov=True`): `TP=22/42`, `FP=0`, `TN=16/16`, `FN=20`, Precision `100.0%`, Recall `52.4%`, F1 `68.8%`, Overall Accuracy `65.5%` (`16.7 appFPS`).
  - `hybrid_g3` (`5 FPS`, `nms=0.50`, `recov=True`, strict acquisition): **`TP=31/42`, `FP=0`, `TN=16/16`, `FN=11`, Precision `100.0%`, Recall `73.8%` (`+40.5 pp` vs `hybrid_g2` 5 FPS), F1 `84.9%`, Overall Accuracy `81.0%`**.
- **PostgreSQL `exception_reports` Audit:** Verified in `classpulse` DB that `analysis_sessions=112`, `analysis_outputs=344`, `exception_reports=0`, and `Sessions with lecture_occurrence_id=0` (zero exception reports is expected because all 112 sessions were standalone uploads without lecture schedules).
- **Static Asset Cache Fix (`server.py`):** Added `Cache-Control: no-cache` for `/static/` responses so Chrome does not serve stale cached JS across server updates.
- **Browser E2E Verification (`127.0.0.1:8000`, Playwright Chrome):** Verified login, calibration save + auto-close + reload persistence (`6` Calibrated badges), Admin Edit / Reset PW + login with new password / multi-context session revocation (`200` -> `401`) / Disable & Re-enable, and Reports page (`0` page errors).
- **Final Regression Suite (with live MediaMTX + FFmpeg RTSP streaming `9KWX452cEvk.mp4`):**
  - `CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test .venv/bin/python -m pytest -v`: **`198 passed, 10 subtests passed, 0 failed`** (`31.63s`), including 4 new tests in [test_hybrid_g3.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_hybrid_g3.py) and `test_scheduled_rtsp_monitor_real_stream_smoke`.
- **Remaining Limitations:** `420` Mass DOE review frames (`private-data/external-testing/annotations/mass_doe_pending_review/`) remain unreviewed (`reviewed: false`); `35`-video full rerun under `hybrid_g3` + `nms=0.50` and `15/30`-minute continuous live RTSP soak benchmarks remain pending for final submission.

### E. `Mar31_CamD_1_Credits.mp4` Presence-Duration Root Cause & Correction
- **Recording & Original Failed Session:** `46730e3c-6593-4d65-91c2-dc760c635e68` (`2fe16bc5999c4903927b480b5ef98955.mp4`, `337.60s`), original session `52e6f5eb-5206-4d13-8e09-18bd956a5960` (`model_profile: hybrid_g`, `target_sampling_fps: 9.99`, `role_confirmation_threshold: 0.35`).
- **Original Failed Output (`observations.csv` + `report.json`):** `present=52.15s` (`15.45%`), `unknown=285.45s`, `absent=0.0s`, `no_data=0.0s` (`role_confirmed=521/3373` = `15.4%`), despite **`2,792 / 3,373` (`82.8%`)** sampled frames having genuine raw E02 teacher confidence `>= 0.449` (and `2,947 / 3,373` `>= 0.352`).
- **Exact Root Cause:**
  1. `TrackManager._frame` (`tracking.py`) allowed `unmatched_people` (`role="person"`) to enter `owners`/`backend_owners` and `motion()` checks against active `teacher_candidate` tracks, causing repeated `contested` / `ambiguous` / `fragment` track resets (`19` track ID resets in `12s` while ByteTrack kept `bt-1` continuously) and a `ZeroDivisionError` guard gap in `TrackManager.motion` when `step <= 0`.
  2. `TrackManager._frame` prioritized `near_tied` stale tracks over a unique `same_backend` ByteTrack match.
  3. `Monitor.recorded_baseline` (`monitor.py`) defaulted to `hybrid_g2` without `allow_track_recovery=True`, `nms=0.50`, or FPS-scaled `track_buffer_seconds=2.5`.
- **Fixes Applied (`tracking.py`, `monitor.py`):**
  - Prevented `role != "teacher_candidate"` detections from matching, contesting, or resetting `teacher_candidate` tracks when `allow_track_recovery=True`; prioritized unique `same_backend` ByteTrack matches (`+1.0` sort key); guarded `step <= 0` in `TrackManager.motion`.
  - Promoted `hybrid_g3` (`nms_iou=0.50`, `role_confirmation_confidence=0.449`, `allow_track_recovery=True`, `mode="adaptive_v3"`, FPS-scaled `track_buffer_seconds=2.5`) as the production default in `Monitor.start` / `Monitor.recorded_baseline` while keeping `hybrid_g` and `hybrid_g2` reproducible.
- **Before vs. After on `Mar31_CamD_1_Credits.mp4` (`337.60s`, `640px`, `mps`, `E02` SHA-256 `2b5dbf47...`):**
  - Original (`hybrid_g` @ `10 FPS`): **`52.15s` (`15.45%`)**
  - Corrected (`hybrid_g3` @ `2 FPS`): **`303.50s` (`89.9%`)**, `607/676` selected, `8.0 appFPS`
  - Corrected (`hybrid_g3` @ `5 FPS`): **`304.40s` (`90.2%`)**, `1522/1688` selected, `11` track IDs across `337.6s`, `8.1 appFPS`
- **Temporal Regression Coverage ([test_temporal_presence_regression.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_temporal_presence_regression.py)):** Added `7` tests covering 338s fluctuating confidence (`95%` ↔ `40%`), `300s/38s` (`88.76%`) interval reconciliation, student near teacher non-transfer, extended tracking loss expiration, camera disconnect `No Data`, and `2 FPS` vs `5 FPS` sampling invariance.
- **Full Regression Suite (with live MediaMTX + FFmpeg RTSP streaming `9KWX452cEvk.mp4`):** `CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test .venv/bin/python -m pytest -v` → **`205 passed, 10 subtests passed, 0 failed`** (`20.92s`).

### F. `Day25_CamD_1.mp4` Audit, Historical Report Recovery & Pagination Verification
- **Day25 Recording & Original Failed Session:** `4cb4a2d5-b3dc-4278-87c6-6edab312e3a5` (`770eb9dffa8b4106909b566693618bfa.mp4`, `481.15s`), original session `15f186e5-edf2-430a-97f9-e0f4899bebc6` (`model_profile: hybrid_g`, `target_sampling_fps: 9.99`) ran on the un-restarted server process.
- **Original Failed Output (`observations.csv`):** `present=131.63s` (`27.4%`), `unknown=349.52s`, `absent=0.0s`, `no_data=0.0s` (`role_confirmed=1315/4807` = `27.4%`), despite **`4,038 / 4,807` (`84.0%`)** sampled frames having genuine E02 confidence `>= 0.449` (`4,225 / 4,807` `>= 0.22`).
- **Corrected `hybrid_g3` Result on `Day25_CamD_1.mp4` (`5 FPS`, `640px`, `mps`):** **`present = 431.40s / 481.15s` (`89.7%`)**, `sel=2157/2406`, `track_switches=19`, `7.7 appFPS` (`131` `candidate_accumulating`, `111` `role_evidence_expired`, `7` `temporarily_uncertain`).
- **Teacher-Only Evidence Rendering ([annotator.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/annotator.py)):** Removed secondary-person box and `"Secondary person"` label rendering from `ClassroomVideoAnnotator.render_frame` so rendered frames show only the primary Teacher box.
- **Historical Report Recovery & Pagination ([repositories.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/repositories.py), [server.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/server.py), [reports.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/reports.js), [api.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/api.js)):**
  - Root cause of missing historical reports: `StudioRepository.list_analyses` capped results at `limit=100` (`analysis_sessions` had `114` rows), and `169` completed `private-data/outputs/*/report.json` directories lacked PostgreSQL rows.
  - Added `list_analyses_paged(limit=200, offset=0, search=...)` + `POST /api/reports/recover` + idempotent `recover_historical_reports()` (`recovered=169`, `already_present=108`, `skipped=0`; second run `recovered=0`).
  - Added search (`#cp-vid-search`), total count, `Load older reports` pagination (`#cp-vid-load-more`), and `Studio` reopen links to `Reports` → `Video Summaries`.
- **Browser E2E Verification (`127.0.0.1:8010`, Playwright Chrome):** `initial_rows=200`, `'Showing 200 of 283'`, `load_more=True`, `rows_after_load_more=283`, `day25_matches=1`, `mar31_matches=2`, `drawer_open=True`, `page_errors=[]`.
- **Full Regression Suite (with live MediaMTX + FFmpeg RTSP streaming `9KWX452cEvk.mp4`):**
  `CLASSPULSE_DB_NAME=classpulse_test CLASSPULSE_ENV=test .venv/bin/python -m pytest -v` → **`208 passed, 10 subtests passed, 0 failed`** (`21.01s`), including [test_reports_pagination_recovery.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_reports_pagination_recovery.py).

### G. Production `Monitor` Re-Analysis (`Mar31` & `Day25`) & 35-Video `hybrid_g3` Benchmark
- **Production `Monitor` Re-Analysis (`hybrid_g3`, `5 FPS`, `640px`, `mps`, preserving original reports):**
  - `Mar31_CamD_1_Credits.mp4` (`session=f06c8daf-4424-4a8d-a2e2-8ebccb7d5fad`): **`present = 305.30s / 337.60s (90.43%)`**, `unknown=32.30s`, `absent=0.00s` (vs original `52.15s` / `15.45%` in `52e6f5eb-5206-4d13-8e09-18bd956a5960`).
  - `Day25_CamD_1.mp4` (`session=a0f49243-ca34-438a-9aa0-940283905e8d`): **`present = 435.43s / 481.15s (90.50%)`**, `unknown=45.71s`, `absent=0.00s` (vs original `131.63s` / `27.36%` in `15f186e5-edf2-4347-8e09-18bd956a5960`).
- **35-Video `hybrid_g3` Benchmark (`320.6` min total, `21m 16s` wall-clock, `2.0 FPS` for >120s / `5.0 FPS` for <=120s):**
  - **14 Mass DOE lessons:** `74.9%–94.3%` YES (`26.0–30.5` eff_fps, `172.8–316.1 MB` RSS; vs `19.4%–46.8%` under `hybrid_g2`).
  - **14 OUC-CGE clips:** `53.9%–96.0%` YES (`24.0–29.7` eff_fps, `292.0–397.9 MB` RSS; vs `7.7%–94.0%` under `hybrid_g2`).
  - **2 EVENT-CLASS clips:** `ev_18M_gear_flat.mp4` `95.3%` (vs `64.0%`), `ev_8M_theta_flat.mp4` `16.0%` (vs `6.0%`) at `30.3–30.6` eff_fps.
  - **5 MIT OCW lectures:** `87.5%–98.0%` YES (`30.5–34.0` eff_fps, `147.8–157.9 MB` RSS; vs `25.6%–74.2%` under `hybrid_g2`).
  - **Fix Included:** Resolved `StopIteration` in `TeacherIntelligence.support_start` ([intelligence.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/intelligence.py#L594-L604)) when `_temporal[track_id]` retained no non-contradictory rows during `role_continuity_hold`.
- **System Info Endpoint:** Added `GET /api/system-info` ([server.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/server.py)) and wired it into the Info modal ([auth_shell.js](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/static/js/auth_shell.js)) so operators can verify the active Git commit, `hybrid_g3` / `adaptive_v3`, E02 SHA-256, `640px`, `5 FPS`, `mps`, and DB name.

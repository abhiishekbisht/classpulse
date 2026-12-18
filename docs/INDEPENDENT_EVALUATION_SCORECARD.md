# ClassPulse AI — Independent Classroom CCTV Evaluation Scorecard

**Date:** 2026-12-18  
**Hardware:** MacBook M2, 8 GB RAM, Apple Silicon `mps`  
**Active Configuration:** `configs/classpulse.yaml` (`teacher_present_conf: 0.50`, `arrival_confirm_sec: 10`, `departure_confirm_sec: 120`, `role_release_sec: 5`, `no_data_after_sec: 60`, `on_time_grace_min: 5`, `not_attended_after_min: 15`, `early_end_cutoff_min: 5`, `presence_criterion: 0.75`)

## 1. Frozen Baseline & Model Checksums
- `artifacts/models/trained/teacher_yolo11n_E02.pt` — SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`
- `artifacts/models/yolo11n.pt` — SHA-256 `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`
- `configs/classpulse.yaml` — SHA-256 `5698c4cc3365b011a6ac928bf583c09bcc89ca7453e42dd54d70596c0ac05531`

## 2. Independent Dataset Manifest & Ground-Truth Status
Manifest saved at `private-data/external-testing/manifests/independent_manifest.json` (`10` held-out clips across `EVENT-CLASS`, `OUC-CGE`, and `MIT OCW 18.06SC`).
- **Human-reviewed bounding-box ground truth:** `58 / 60` frames reviewed in `MIT18_06SC_110526_B2_300k_annotation_template.json` (`42` positive, `16` negative, `2` unreviewed excluded).
- **Stationary classroom CCTV clips (`ev_8M_theta_flat.mp4`, `ouc_high_*`, `ouc_low_*`):** Video-level inference and runtime metrics measured directly; per-frame human bounding-box/presence ground truth is **UNMEASURED** (no fabricated labels).

## 3. Held-Out Stationary CCTV & Lecture Scorecard (`640px`, `5 FPS` sampling, `mps`)
Source JSON: `private-data/external-testing/results/held_out_cctv_eval.json`

| Clip | Dataset / Perspective | Sampled | Teacher YES | Predicted Presence | Mean Conf | Effective FPS | Mean Latency | Precision / Recall / F1 / mAP |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `ev_8M_theta_flat.mp4` | EVENT-CLASS (wide-angle ceiling) | 150 | 11 | 7.3% | 56.1% | 22.89 | 40.8 ms | UNMEASURED |
| `ouc_high_v3.mp4` | OUC-CGE (stationary high-res) | 50 | 28 | 56.0% | 70.4% | 25.57 | 36.5 ms | UNMEASURED |
| `ouc_high_v4.mp4` | OUC-CGE (stationary high-res) | 75 | 53 | 70.7% | 75.5% | 34.64 | 26.4 ms | UNMEASURED |
| `ouc_high_v8.mp4` | OUC-CGE (stationary high-res) | 75 | 68 | 90.7% | 76.9% | 33.75 | 27.2 ms | UNMEASURED |
| `ouc_high_v11.mp4` | OUC-CGE (stationary high-res) | 50 | 40 | 80.0% | 69.9% | 34.55 | 26.4 ms | UNMEASURED |
| `ouc_low_v2.mp4` | OUC-CGE (stationary low-res) | 26 | 10 | 38.5% | 70.3% | 35.69 | 25.8 ms | UNMEASURED |
| `ouc_low_v5.mp4` | OUC-CGE (stationary low-res) | 26 | 9 | 34.6% | 66.7% | 34.71 | 26.3 ms | UNMEASURED |
| `ouc_low_v10.mp4` | OUC-CGE (stationary low-res) | 26 | 10 | 38.5% | 89.5% | 33.33 | 27.7 ms | UNMEASURED |
| `mit_a2.mp4` | MIT OCW 18.06SC (lecture cam) | 300 | 270 | 90.0% | 93.3% | 30.88 | 31.5 ms | UNMEASURED |
| `mit_edu.mp4` | MIT OCW 18.06SC (lecture cam) | 300 | 269 | 89.7% | 87.9% | 35.04 | 27.5 ms | UNMEASURED |

### Verified 58-Frame Unseen Bounding-Box & Presence Ground Truth (`MIT18_06SC_110526_B2_300k`)
- **E02 Detector (`mAP@0.5` / `mAP@0.5:0.95`):** `0.7165` / `0.2898`
- **Experiment A (E02-only):** Precision `70.83%`, Recall `80.95%`, F1 `75.56%` (`TP=34, FP=14, FN=8`, coverage `100%`)
- **Experiment G (Hybrid G):** Precision `70.83%`, Recall `80.95%`, F1 `75.56%`, Selective Accuracy `100%`, Decision Coverage `39.66%` (`35` unresolved frames, `0` false teacher confirmations)

## 4. Failure Diagnosis on Stationary CCTV
1. **Wide-Angle Distortion & Small Teacher Scale (`ev_8M_theta_flat.mp4`):** `7.3%` predicted presence (`56.1%` mean conf) due to ceiling wide-angle distortion and small teacher pixel height at `640px`.
2. **Low-Resolution / Occlusion (`ouc_low_v2/v5/v10.mp4`):** `34.6%–38.5%` predicted presence when the teacher moves behind student rows or faces away from the elevated camera.
3. **Unresolved Temporal Decisions (`Hybrid G`):** Strict spatial/freshness gating left `35/58` unseen frames unresolved (`39.66%` coverage) prior to `adaptive_v2` continuity hold (`role_release_sec: 5`).

## 5. Demonstration Videos & Artifacts
1. **Wide-angle classroom CCTV:** `private-data/external-testing/results/demo/annotated_ev_8M_theta_flat.mp4` (`900` frames)
2. **Stationary classroom CCTV:** `private-data/external-testing/results/demo/annotated_ouc_high_v4.mp4` (`449` frames)
3. **Lecture hall continuous tracking:** `private-data/external-testing/results/demo/annotated_mit_a2.mp4` (`1796` frames)
- **Screenshots:** `private-data/external-testing/results/screenshots/*_yes.jpg` and `*_no.jpg`

## 6. Automated Regression & End-to-End Verification
- **Full `pytest` suite (with live MediaMTX + FFmpeg RTSP):** `187 passed, 10 subtests passed, 0 failed` (`20.86s`).
- **Official Acceptance Tests (`tests/test_official_requirements_acceptance.py`):** `25/25` passed (arrival/departure boundaries, delayed arrival recovery, traceable 15m report correction, occlusion, sitting teacher continuity, 75% criterion, confidence colours, `N/A` tracking-only frames, calibration/scheduling persistence).
- **Chrome E2E Workflow:** Verified Login → Classrooms → Timetable → Upload `ouc_high_v4.mp4` → `100%` analysis → Report modal & exports, plus Live RTSP **Connect → Start detection → Stop → Disconnect** on `rtsp://127.0.0.1:8554/classroom`.

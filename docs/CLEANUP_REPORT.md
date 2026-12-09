# ClassPulse AI — Repository Cleanup & Artifact Retention Report (F20)

**Date:** 2026-12-09  
**Policy:** Conservative hygiene pass — remove only verified temporary/regenerable scratch artifacts while preserving 100% of trained weights, datasets, original recordings, institutional authorizations, recovery evidence, historical M1–M6 research artifacts, QA acceptance screenshots, and tests.

---

## 1. Actions Performed & Workspace State Verified
1. **Removed Temporary QA Sandbox Runtime (`private-data/qa-server/root/`):**
   - Stopped temporary port `8012` QA uvicorn daemon and removed the disposable `private-data/qa-server/root/` working directory created during interactive acceptance testing (~`20 KiB` residual).
2. **Checked Bytecode & OS Metadata Clutter (`find . -maxdepth 4` outside `.venv` & `.git`):**
   - Verified `0` remaining `.pyc`, `__pycache__/`, `.DS_Store`, or temporary `.m35-final-*.log` files in tracked source trees (ongoing tests run with `PYTHONDONTWRITEBYTECODE=1`).
   - `.gitignore` preserves exclusions for `/.venv/`, `__pycache__/`, `*.py[cod]`, `/private-data/`, `/artifacts/`, `/runs/`, `/notebooks/`, `*.pt`, `*.mp4`, `*.sqlite3`, `.DS_Store`, and `*.log` (user's pre-existing working modification preserved untouched).

---

## 2. Preserved Institutional, Research & Recovery Assets (Verified on Disk)

| Directory / Asset Group | Files | Logical Size | Retention Status & Reason |
|---|---:|---:|---|
| `artifacts/models/` | 5 | `105.66 MiB` | **PRESERVED:** Active selected `teacher_yolo11n_E02.pt` (`2b5dbf47...`) and comparator weights (`yolo11n.pt`, `yolo11s.pt`, `scb5_yolov7.pt`). Excluded from source-only bundles. |
| `artifacts/recovery/` | 6 | `55.94 MiB` | **PRESERVED:** `E02_bbRhUt` recovery provenance and SHA-256 verification evidence. |
| `artifacts/training/` | 30 | `205.16 MiB` | **PRESERVED:** Training run artifacts (`E02_yolo11n_full` `results.csv`, `args.yaml`, weights). |
| `artifacts/evaluation/` | 61 | `4.78 MiB` | **PRESERVED:** SCB5 curves, confusion matrices, and metadata plots. |
| `artifacts/research/` | 9 | `0.33 MiB` | **PRESERVED:** Immutable M3.5, M4, M6 outputs plus new Package D `D1_release_benchmark` outputs. |
| `artifacts/audit/` | 4 | `0.10 MiB` | **PRESERVED:** Dataset integrity plots from M3.1B audit. |
| `runs/` | 33 | `13.54 MiB` | **PRESERVED:** Historical Ultralytics run directories. |
| `notebooks/` | 5 | `0.46 MiB` | **PRESERVED:** Exploratory notebooks (`01`–`04` + README); optional, excluded from runtime deployment. |
| `private-data/recordings/` | 2 | `705.83 MiB` | **PRESERVED:** Institutional and local media storage (never modified). |
| `private-data/recording-authorizations/` | 5 | `0.46 MiB` | **PRESERVED:** Imported institutional authorization evidence (`GGI-EMAIL-2026-12-02-SAMPLE-DATASET`). |
| `private-data/model-testing/` | 14 | `18.95 MiB` | **PRESERVED:** Scoped E02 60s exam-hall diagnostic video and metrics (`e02_exam_60s/`). |
| `private-data/qa-screenshots/` | 27 | `7.16 MiB` | **PRESERVED:** Chrome DevTools Package C acceptance screenshots across `1440×900`, `1280×800`, and `390×844`. |

---

## 3. Packaging & Handoff Guidance
- **Source-only repository checkouts** remain clean and lightweight (`classpulse/`, `ml/`, `web/`, `configs/`, `tests/`, `docs/`, `requirements*.txt`, `constraints-mac-arm64.txt`) with `git status` free of model/media binaries.
- **Demonstration packages** must exclude `artifacts/models/yolo11s.pt`, `scb5_yolov7.pt`, `notebooks/`, and any unauthorized institutional footage under `private-data/` unless explicit distribution rights (`F13`) are obtained.
- **Rollback:** All removed runtime caches/QA sandbox files are deterministically regenerable via `python -m unittest` and `private-data/qa-server/launch_qa.py`.

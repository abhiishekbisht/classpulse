# ClassPulse AI 2.0 — Technical Summit Demonstration Guide

## 1. Launch the Local Dashboard
```sh
cd /Users/datalynx/Downloads/classpulse_starter
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1 --lifespan on
```
Open `http://127.0.0.1:8000` in Chrome.

## 2. Offline VisionTrack-Style Comparison Artifacts
Pre-rendered H.264 MP4 demonstrations (backed by real `E02` + `yolo11n` MPS inference):
- **Positive blackboard lecture (Hybrid Experiment E):** `private-data/external-testing/outputs/selected_configuration/selectedE_mit_a1.mp4`
- **3-Panel Comparison (Original | Raw E02 Exp A | Hybrid Exp E) on student-only room:** `private-data/external-testing/outputs/selected_configuration/comparison_ouc_high_v1.mp4`
- **Held-out seated teacher (Prof. Gilbert Strang):** `private-data/external-testing/outputs/selected_configuration/selectedE_mit_edu.mp4`
- **Ablation Chart (Experiments A–F):** `private-data/external-testing/reports/experiment_comparison.png`

## 3. Re-running Experiments A–F or Exporting an Authorized Video
```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.hybrid_experiments --help
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m classpulse.annotator --recording-id "<APPROVED_ID>" --output out.mp4
```

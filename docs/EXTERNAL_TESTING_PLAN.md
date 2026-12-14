# ClassPulse AI 2.0 — External Testing & Optimization Plan

## Phase 0 Baseline Findings (14 December 2026)

### Environment & Hardware Verification
- **Git state:** `HEAD` at `d522a01` on `main` (`M .gitignore` preserved untouched).
- **Regression baseline:** 243/243 passing tests (verified in isolated temporary copy), `node --check web/app.js` passing.
- **Python & ML stack (`.venv`):** Python 3.11, `torch==2.15.0` (`mps_avail=True`, `mps_built=True`), `ultralytics==8.4.230`, `cv2==4.14.0`, `fastapi==0.165.2`, `lap==0.5.14` (`BYTETracker` operational).
- **FFmpeg:** `ffmpeg 9.0.2` with `libx264` encoder available.
- **Disk space:** `18 GiB` available on `/System/Volumes/Data` (must maintain `>= 15 GiB` free -> effective external testing budget capped at `<= 2.5–3.0 GB` total).
- **Ports:** `8000` and `8012` free.
- **Model weights present:**
  - `artifacts/models/yolo11n.pt` (5.4 MB)
  - `artifacts/models/trained/teacher_yolo11n_E02.pt` (5.2 MB)
  - `artifacts/models/trained/teacher_nano_baseline.pt` (5.2 MB)
  - `artifacts/models/yolo11s.pt` (18 MB)
  - `artifacts/models/scb5_yolov7.pt` (71 MB)

### Integration Gaps Identified in Phase 0
1. **Experiment harness (`ml/hybrid_experiments.py`):** Evaluates pre-supplied `teacher_predictions` / `person_predictions` dicts; needs a real neural inference + disk-cache runner (`E02` + `yolo11n.pt` keyed by recording checksum, model checksum, resolution, and FPS) so Experiments A–F run on real downloaded MP4s without rerunning inference for rule sweeps.
2. **Application pipeline (`classpulse/session.py`, `classpulse/server.py`, `web/`):**
   - `TeacherIntelligence.explain_candidate()` is wired into `Session` (`factor_breakdown` in `TeacherDecision.evidence`), **but** `UltralyticsByteTrackAdapter` and `PostureEstimator` are not yet wired into live/recorded `Session` execution.
   - `ClassroomVideoAnnotator` (`classpulse/annotator.py`) has a CLI (`render_authorized_recording`), **but** needs a FastAPI endpoint and UI controls in `web/index.html` / `web/app.js` for annotated MP4 export, original/annotated toggle, and teacher-role factor explanations.

## Autonomous Execution Checklist
- [x] **Phase 0:** Inspect repository, environment, MPS, ByteTrack, FFmpeg, disk budget, and integration gaps.
- [ ] **Phase 1:** Research, license-check, and download eligible adult/university classroom videos (`<= 2.5 GB`, `>= 15 GB` free) into `private-data/external-testing/` with manifests (`sources.json`, `video_inventory.csv`, `download_log.json`).
- [ ] **Phase 2:** Categorize downloaded clips into scenarios `TC01`–`TC20` and split into `development/` vs `held-out/` (no same-recording leakage).
- [ ] **Phase 3:** Normalize videos to H.264 `yuv420p` MP4 (`<= 1280x720`, `-movflags +faststart`) and verify OpenCV decode, seeking, and browser compatibility.
- [ ] **Phase 4:** Run real `E02` + `yolo11n` neural inference on MPS with prediction caching and evaluate Experiments A–F on shared development intervals.
- [ ] **Phase 5:** Run staged parameter & rule sweeps (spatial, temporal, posture, negative scenarios), select and freeze optimal configuration, then evaluate `held-out/`.
- [ ] **Phase 6:** Generate VisionTrack-style annotated H.264 MP4s for Experiments A–F, selected config, and side-by-side comparisons.
- [ ] **Phase 7 & 8:** Wire ByteTrack, Posture, and Annotated MP4 export/Studio improvements into `Session`/`server.py`/`web/`, then run full Chrome browser QA at `1440x900`, `1280x800`, and `390x844` with screenshots.
- [ ] **Phase 9, 10 & 11:** Validate punctuality policy, human-reviewable ground-truth workflow & metrics, and M2 8 GB memory/FPS benchmarks.
- [ ] **Phase 12 & 13:** Fix observed defects, run full regression suite, write all required `docs/*.md` deliverables and `CHANGELOG.md`, and commit locally.

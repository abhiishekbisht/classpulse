# ClassPulse 2.0 — Hybrid Model and Rule-Based Intelligence Implementation Plan

## Objective & Faculty Guidance Alignment
ClassPulse 2.0 shifts primary effort away from large custom dataset collection and model retraining toward a **hybrid computer-vision and rule-based classroom intelligence pipeline** running locally on Apple Silicon (`MacBook M2`, `8 GiB` unified RAM, `256 GB` storage, `MPS` acceleration where supported).

Core principles:
1. **No unnecessary retraining or model downloads:** Reuse existing local `yolo11n.pt` pretrained person detection and `artifacts/models/trained/teacher_yolo11n_E02.pt` (`teacher_yolo11n_E02_recovered_v1`, subject to verified usage rights).
2. **Offline video processing first:** Process authorized recorded MP4s deterministically using actual source presentation timestamps (`PTS`), without facial recognition or personal identity inference.
3. **Explainable, non-calibrated role evidence:** Keep raw detector `YES/NO` and confidence separate from confirmed teaching-role state; report explicit factor contributions with `calibrated_probability=False`.
4. **Institutional authorization safeguards:** Enforce `RecordingCatalog.analysis(...)` and `RecordingCatalog.exam_diagnostic(...)` before decoding or rendering any media.

## Fifteen Intelligence Modules

| # | Module | Implementation | Purpose |
|---|---|---|---|
| 1 | Person detection engine | `classpulse/detectors.py` (`LocalDetector`) | Pretrained `yolo11n.pt` person proposals (AGPL-3.0, gated by `person_license_confirmed`) |
| 2 | Teacher candidate detection engine | `classpulse/detectors.py`, `classpulse/fusion.py` (`Fusion`) | Existing `E02` candidate boxes + person-overlap association |
| 3 | Multi-object tracking engine | `classpulse/tracking.py` (`UltralyticsByteTrackAdapter`, `TrackManager`) | Real Ultralytics `BYTETracker` (`lap==0.5.14`) + time-aware anonymous track IDs |
| 4 | Teaching-zone & seating-zone calibration | `classpulse/calibration.py` (`CameraCalibration`) | Normalized polygon zones (`teaching_zones`, `seating_zones`, `ignored_zones`) |
| 5 | Entry & exit detection | `classpulse/calibration.py`, `classpulse/session.py` | Doorway segment crossing with hysteresis and side-change verification |
| 6 | Movement trajectory analysis | `classpulse/tracking.py`, `classpulse/intelligence.py` | Bounded trail displacement, speed, and pacing diagnostics |
| 7 | Zone dwell-time analysis | `classpulse/intelligence.py` (`CandidateEvidence.dwell_seconds`) | Accumulated time in teaching zone vs. seating zone |
| 8 | Optional posture & gesture estimation | `classpulse/posture.py` (`PostureEstimator`, `PostureEstimate`) | Aspect-ratio/motion cues plus optional 17-keypoint COCO pose parsing |
| 9 | Temporal evidence aggregation | `classpulse/intelligence.py` (`TeacherIntelligence`) | Sliding-window positive/contradiction evidence across frames |
| 10 | Explainable teaching-role scoring | `classpulse/intelligence.py` (`explain_candidate`) | Per-factor breakdown (`calibrated_probability=False`) |
| 11 | Competing-candidate & uncertainty handling | `classpulse/intelligence.py`, `classpulse/session.py` | Ambiguity margin checks, `uncertain` states, and abstentions |
| 12 | Punctuality & presence calculation | `classpulse/policy.py`, `classpulse/session.py` | Source-timestamped Class Start, Early End, and 1,800s denominator summaries |
| 13 | Continuous bounding-box visualization | `classpulse/annotator.py` (`ClassroomVideoAnnotator`) | `[ROLE]` / `[CAND]` / `[PERSON]` boxes, trails, zones, HUD, no stale boxes across `no_data` |
| 14 | Annotated MP4 generation | `classpulse/annotator.py` (`annotate_video_from_states`, `render_authorized_recording`) | Browser-playable `libx264` MP4 + SHA-256 JSON summary via `RecordingCatalog.analysis` |
| 15 | Evidence-backed report generation | `classpulse/reporting.py`, `classpulse/detection_store.py` | Immutable SQLite revisions, saved evidence frames, JSON/CSV/HTML exports |

## Experiment A–F Evaluation Strategy (`ml/hybrid_experiments.py`)
Evaluate existing models **before** collecting additional data or retraining:
- **Experiment A:** Teacher detector (`E02`) only.
- **Experiment B:** Teacher detector + `yolo11n` person detection (`Fusion`).
- **Experiment C:** Models + real `BYTETracker` (`UltralyticsByteTrackAdapter`).
- **Experiment D:** Models + tracking + spatial calibration rules (`CameraCalibration`).
- **Experiment E:** Models + tracking + spatial and temporal rules (`TeacherIntelligence`).
- **Experiment F:** Additional posture/gesture estimation (`PostureEstimator`), adopted only if held-out metrics improve within MacBook M2 memory and latency budgets.

Measured metrics across separate **development** and **held-out test** recordings (covering student presentations, seated teachers, student-only rooms, and multiple standing people):
- `precision`, `recall`, `f1_score`
- `false_teacher_confirmations`, `unresolved_cases`
- `tracking_continuity`
- `arrival_time_error_seconds`, `presence_duration_error_seconds`

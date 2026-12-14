# Recorded session architecture

OpenCV supplies decoded frames and presentation timestamps. The recording adapter establishes lecture zero at the first frame. A detector returns original-image pixel xyxy, raw confidence, frame and model provenance. Fusion suppresses same-class duplicate boxes and optionally associates overlapping person evidence. Tracking and role inference operate within one lecture. Calibration converts each box foot to normalized image coordinates. A finite doorway segment, sustained side change and subsequent role evidence can establish a directional event.

The policy integrates non-overlapping elapsed intervals. SQLite stores immutable report revisions and mutable review decisions as new revisions under a transaction. FastAPI reads the latest local snapshot and serves the single-page dashboard. Exports include revision history. Report review is local and requires a trusted localhost deployment.

## Session execution

Both the CLI and the single-process FastAPI monitor call classpulse.session.Session.run with timestamped Frame objects and injected detectors. OpenCV media timestamps are normalized at the source. Scripted sessions advance the source clock without sleeping. The managed worker owns cancellation, source cleanup and its latest snapshot. An interrupted worker appears failed on restart; persisted observations and report revisions remain available. Start a fresh session to continue. Pausing and resuming a decoded recording are unsupported.

Fusion supplies teacher-class observations and spatially associated person boxes. A person-only continuation of the last confirmed role can contribute inferred time for up to two seconds. Generic scores never qualify as teacher-class confidence. Gaps reset track/role/doorway continuity. Source intervals keep directly observed and inferred presence separate. Estimated presence includes both, whereas the confirmed lower bound uses direct presence. Scripted reviewed-empty frames are explicit ground truth only for the demonstration.

Managed and CLI sessions share the SQLite report and event store. Events retain source, confirmation and processing times, provenance, evidence references and revision numbers. Snapshot updates use atomic replacement. SQLite commits and snapshot replacement are separate operations; an abrupt exit can leave the last displayed frame behind the ledger. Use one Uvicorn worker.

## Hybrid Model & Rule-Based Intelligence Layer

ClassPulse extends the core detector pipeline with modular spatial, temporal, posture, and visualization layers ([CLASSPULSE_2_IMPLEMENTATION_PLAN.md](file:///Users/datalynx/Downloads/classpulse_starter/docs/CLASSPULSE_2_IMPLEMENTATION_PLAN.md)):

- **Tracking (`classpulse/tracking.py`):** `UltralyticsByteTrackAdapter` wraps `ultralytics.trackers.byte_tracker.BYTETracker` (`lap==0.5.14`) and feeds `TrackManager` with time-aware anonymous track IDs (`T-1`, `T-2`, ...) without facial or personal identity inference.
- **Posture & Gesture (`classpulse/posture.py`):** `PostureEstimator` provides lightweight bounding-box geometry cues (upright/seated/raised-arm) and optional COCO 17-keypoint pose parsing with explicit `calibrated_probability=False`.
- **Explainable Role Intelligence (`classpulse/intelligence.py`):** `TeacherIntelligence.explain_candidate()` records transparent per-factor evidence contributions (detector confidence, teaching-zone dwell, seating contradiction, trajectory, posture) alongside competing-candidate ambiguity handling.
- **Continuous Annotated MP4 Export (`classpulse/annotator.py`):** `ClassroomVideoAnnotator`, `annotate_video_from_states()`, and `render_authorized_recording()` render VisionTrack-style H.264 MP4s (zones, trails, HUD, timeline bar) strictly through `RecordingCatalog.analysis(...)`, clearing boxes on `camera_health == "no_data"` or stale intervals.

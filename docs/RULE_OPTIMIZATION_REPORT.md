# Rule & Parameter Optimization Report

Saved raw sweep results: `private-data/external-testing/reports/param_sweep_dev.json`.

## Staged Optimization on Cached Development Predictions
1. **Stage 1 (Candidate & High Threshold):** Swept `threshold` in `{0.35, 0.45, 0.55, 0.65}` with `new_track_thresh=max(0.25, threshold - 0.15)` in `UltralyticsByteTrackAdapter`. Lowering the candidate track threshold to `0.35` improved continuity on the instructor while spatial + temporal rules rejected student-only `seating_zone` boxes.
2. **Stage 2 (Temporal Window, Role Threshold & Dwell):** Swept `temporal_window` (`{5.0, 10.0, 20.0}`), `role_threshold` (`{0.55, 0.65, 0.75}`), and `minimum_dwell_seconds` (`{0.0, 3.0, 5.0}`).
3. **Selected Frozen Configuration:**
   - `threshold = 0.35`
   - `temporal_window = 5.0s`
   - `role_threshold = 0.65`
   - `minimum_dwell_seconds = 0.0s`
   - **Dev result:** `selective_accuracy = 1.000`, `false_teacher_confirmations = 0`, `decision_coverage = 0.6589`, `unresolved_cases = 131`.
4. **Stage 3 (Posture Check):** Geometry-based `PostureEstimator` (Experiment F) produced identical accuracy (`0.9915` held-out, `FTC = 2`), so no extra neural pose model download was warranted.

## Bugs Fixed During Optimization
1. **`ml/hybrid_experiments.py` (`new_track_thresh`):** Fixed `new_track_thresh=0.10` creating spurious tracks on `0.10–0.24` noise.
2. **`ml/hybrid_experiments.py` (negative-evidence spatial rule):** Marked candidates strictly inside `seating_zone` and outside `teaching_zone` as `contradictory=True` regardless of raw E02 confidence, preventing student-only group-work rooms from triggering false teacher confirmations.
3. **`classpulse/intelligence.py` (`explain_candidate`):** Scoped `spatial_support_term` strictly to `mode == "temporal_spatial"` so `behavioral_diagnostics=True` never alters `role_decision` in baseline/temporal modes.

# Tracking Continuity & Failure Analysis

## Audit of Track Counts & ID Switches
- **Measurement basis:** `id_switches` in `ml/hybrid_experiments.py` is measured via frame-to-frame IoU continuity (`_iou_track_id_switches`, IoU >= 0.40 with changed track ID), **not** manually annotated MOT ground truth.
- **Root causes identified:**
  1. `UltralyticsByteTrackAdapter` previously defaulted to `new_track_thresh=0.10`, `track_buffer=16`, `match_thresh=0.80`, spawning spurious tracks on `0.10–0.24` noise.
  2. Overlapping candidate boxes (`IoU >= 0.45`) from `E02` were passed without same-frame deduplication, creating phantom competing tracks.

## Fixes Implemented ([classpulse/tracking.py](file:///Users/datalynx/Downloads/classpulse_starter/classpulse/tracking.py), [ml/hybrid_experiments.py](file:///Users/datalynx/Downloads/classpulse_starter/ml/hybrid_experiments.py))
- Added `deduplicate_detections(detections, iou_threshold=0.45)` before `UltralyticsByteTrackAdapter.update()`.
- Updated `UltralyticsByteTrackAdapter` defaults to `new_track_thresh=0.25`, `track_buffer=30`, `match_thresh=0.85`.
- Preserved `backend_track_id` (`bt-*`) mapping inside `TrackManager.update()`.

## Measured Tracking Continuity
- **Dev (11 clips):** Reduced track fragmentation from `159` unique tracks / `104` switches (pre-fix 10 clips) to `131` unique tracks / `65` switches across `11` clips (remaining switches occur primarily in dense multi-student `OUC-CGE` group tables with mutual occlusion).
- **Single-clip `mit_a1.mp4` (640px):** `13` tracks / `8` switches at `2 FPS`, `12` / `8` at `5 FPS`, `11` / `7` at `10 FPS`.

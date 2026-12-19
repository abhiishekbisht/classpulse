# Temporal Presence Engine V3 Evaluation & Uncertainty Attribution

**Checkpoint:** Continuing from `9dba9a7` on `main` (2026-12-19).

## 1. Root Cause of `Nw4R3HwwiUY.mp4` Uncertainty (`1,097.06 s` / `50.93%`)

Using [uncertainty_attribution.py](file:///Users/datalynx/Downloads/classpulse_starter/scripts/uncertainty_attribution.py) (`private-data/audits/v3/Nw4R3HwwiUY_attribution.json`), duration-weighted primary-reason attribution over all `10,760` samples (`2,154.12 s`) established:

- **`track_association_rejected` (`physical_correspondence_unverified`):** **`963.36 s` (`87.8%` of all uncertainty!)**
- `no_viable_teacher_candidate`: `51.85 s`
- `short_occlusion_unreconciled`: `48.85 s`
- `missing_candidate_observation`: `23.02 s`
- `role_confirmation_expired`: `9.41 s`
- `temporal_evidence_expired`: `4.40 s`
- `persistent_primary_retained`: `1.40 s`
- `no_current_person_or_track_lost`: `0.80 s` (`0.07%`)

All `3` episodes `> 30 s` (`58.46 s`, `42.84 s`, `32.43 s`) and `7` of the top `10` longest episodes were `physical_correspondence_unverified`.

### Exact Code Mechanism Found (`classpulse/session.py`)

When the primary track (`T1`) was lost (e.g., occlusion or camera cut), `fresh_acquisition_after_track_loss` required:
1. `historical is None` (blocked for `8.0 s` while `T1` waited for `lost_track_retention_seconds`), AND
2. `acquired.track_id not in primary.seen_while_supported` (permanently blocked if the replacement track `T2` had appeared even once while `T1` was supported!).
Meanwhile, `primary.allows_switch()` required `historical is not None` and `self.role_evidence < minimum_confidence`, which never decayed while `T1` was unobserved. This deadlocked `primary.track_id` on dead tracks for 30–58 s while valid lecturer candidates were present in `tracked`.

## 2. ByteTrack Frame-Rate Audit

Inspected installed `ultralytics.trackers.byte_tracker.BYTETracker.__init__(self, args)`: sets `self.max_frames_lost = args.track_buffer` directly. `UltralyticsByteTrackAdapter` converts `track_buffer_seconds * effective_fps` correctly (`12` frames at 5 FPS = `2.4 s`, `25` frames at 10 FPS = `2.5 s`).

## 3. Temporal V3 Deadlock Fix Implemented (`classpulse/session.py`)

- Preserves full protection of `primary.track_id` during brief dips (`<= role_continuity_hold_seconds = 3.0 s`).
- After `t - primary.last_supported > role_continuity_hold_seconds`, allows **fresh, uninherited acquisition** (`primary.acquire(acquired.track_id, t)`) when a verified, non-ambiguous, non-contradictory candidate passes full acquisition duration (`>= confirmation_span_seconds`).
- After `t - primary.last_supported > tracked_continuity_hold_seconds` with no candidate, releases the dead primary association (`primary.leave_view()` + `teacher_intelligence.reset_role()`).
- Zero role history or confidence is inherited across tracks.

## 4. Before-and-After & Untouched Holdout Results (`5 FPS`, Hybrid G3, MPS)

| Recording (Role) | Duration | Direct s | Inferred s | Supported s (%) | Unknown s (%) | Episodes `> 30 s` | Max Unknown | Wall s / RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Nw4R3HwwiUY.mp4` (V2 baseline) | 2,154.12 | 850.05 | 207.01 | 1,057.06 (49.07%) | 1,097.06 (50.93%) | 3 | 58.46 s | 375.87 / 529.0 MB |
| `Nw4R3HwwiUY.mp4` (**V3 fix**) | 2,154.12 | **1,245.64** | **276.88** | **1,522.52 (70.68%)** | **631.60 (29.32%)** | **0** | **21.02 s** | 347.62 / 594.7 MB |
| `HyDTdzEc6mA.mp4` (V2 baseline, matched) | 1,664.62 | 717.59 | 261.09 | 978.68 (58.79%) | 685.94 (41.21%) | 1 | 31.07 s | 260.18 / 598.6 MB |
| `HyDTdzEc6mA.mp4` (**V3 untouched holdout**) | 1,664.62 | **858.36** | **312.40** | **1,170.76 (70.33%)** | **493.87 (29.67%)** | **0** | **26.48 s** | 255.47 / 592.6 MB |

*Note: Reduced uncertainty reflects elimination of a verified tracking-association deadlock, not independently measured field accuracy (no human-reviewed ground-truth labels exist).*

## 5. Verification & Reconciled Attribution

- Reconciled canonical `unknown` attribution in [uncertainty_attribution.py](file:///Users/datalynx/Downloads/classpulse_starter/scripts/uncertainty_attribution.py) (`Nw4R3HwwiUY`: `631.598 s` canonical vs `631.596 s` reason sum, `145` track/acquisition switches; `HyDTdzEc6mA`: `493.868 s` canonical vs `493.870 s` reason sum, `91` track/acquisition switches).
- Added 6 negative safety & reconciliation tests in [test_fresh_acquisition_safety.py](file:///Users/datalynx/Downloads/classpulse_starter/tests/test_fresh_acquisition_safety.py).
- Added deterministic deadlock regression test (`test_dead_primary_track_releases_after_hold_and_reacquires_new_candidate`) in `tests/test_temporal_engine_v2.py`.
- Added end-to-end PostgreSQL + API + PDF/CSV/JSON export test for the combined `09:00–09:55` Class Start & Early End scenario in `tests/test_scheduled_reports_e2e.py`.
- **Pyright:** `0` errors, `0` warnings across `139` files.
- **Static checks:** `node --check`, `compileall`, `git diff --check` passed.
- **Full `pytest` with MediaMTX + FFmpeg RTSP & PostgreSQL:** **`300 passed, 10 subtests passed, 0 failed`** (`50.22s`).

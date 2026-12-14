# ClassPulse Studio 3.0 — Phase 1 Browser QA Report

## Agents & Skills Applied
- Applied `redesign-existing-projects` (dark charcoal `#101113` surfaces, single desaturated accent `#c0ef80`, tabular numerals, no decorative gradients, progressive disclosure) and `frontend-a11y` (`role="radiogroup"`, `aria-checked`, `aria-live="polite"`, `focus-visible` outlines, dialog accessibility).
- Executed directly without spawning redundant conflicting subagents so `studio.html`/`studio.css`/`studio.js` remained single-owner.

## Playwright + Google Chrome Verification (Port `8012`, Isolated QA Copy)
- **Viewports verified:** `1440×900` (`studio_1440_empty.png`, `studio_1440_feed.png`, `studio_1440_analyzed.png`, `studio_1440_annotated.png`), `1280×800` (`studio_1280_desktop.png`), `390×844` (`studio_390_mobile.png`).
- **Layout overflow:** `overflow_1280 = false`, `overflow_390 = false` (after tightening `<= 570px` header controls and `.controls select` width).
- **HTTP 5xx errors:** `0` (`[]`). (`1` expected 404 for `/favicon.ico` when no favicon is served).
- **Verified interactions:**
  - Empty initial state (`Start analysis`, `Clear`, `Export annotated video` disabled).
  - Source selector toggling (`Upload video` ↔ `Live feed` ↔ `Webcam`) with progressive disclosure.
  - `About` modal open/close.
  - `mit_a1.mp4` upload (`Authorization required` state when unapproved) → authorized + validated → `Hybrid G` (`640px · 5 FPS · mps`) analysis (`300` frames, `COMPLETED`) → seek `15.0s` (`T0010 (Confirmed)`) → `Export annotated video` → `Show annotated video` toggle.
  - `/legacy` route serves the 10-view Operations Console intact (`legacy_route_ok = true`).
- **Bugs caught & fixed during QA:**
  1. Moved `#studio-occurrence` and `#validate-btn` out of `#studio-empty` into `.controls` so they stay accessible after video preview opens.
  2. Fixed validation check in `web/studio.js` from `row.validated` to `row.processing_status === 'validated' || row.first_frame_decoded`.
  3. Synced `#studio-stage` aspect ratio (`rw / rh`) and `metric-role` on video seek, and tightened `<= 570px` mobile header/select widths to eliminate `390px` horizontal overflow.

# ClassPulse AI — Design System (`DESIGN.md`)

## 1. Product Design Philosophy & Reference Direction
ClassPulse AI is an institutional classroom monitoring and punctuality intelligence application. Inspired by Nixtio's Smart Real Estate Dashboard UI, the interface uses a **calm, warm, architectural light aesthetic** built around generous breathing room, crisp hairline borders, restrained sage and amber accents, and clean geometric typography—paired with a focused dark video viewing stage (`#0E1311`) only where live or recorded video is rendered.

## 2. Typography System
- **Primary Typeface:** `Urbanist` (weights `300–700`, self-hosted variable WOFF2 under `classpulse/static/fonts/` with SIL Open Font License 1.1).
- **Body Base:** `font-family: 'Urbanist', sans-serif; font-weight: 400; letter-spacing: -0.01em; font-size: 15px; line-height: 1.5;` (`h1`: `-0.025em`, small labels/buttons/tables: `0`).
- **Scale:**
  - Page heading (`h1`): `28px–34px`, weight `600`, tracking `-0.03em`
  - Section heading (`h2`): `18px–20px`, weight `600`, tracking `-0.025em`
  - Metric value: `28px–34px`, weight `600`, `font-variant-numeric: tabular-nums`
  - Body: `14px–15px`, weight `400`
  - Labels & captions: `12px–13px`, weight `500`
- **Tabular Numerals:** All confidence percentages, FPS, timestamps, durations, and presence ratios use `font-variant-numeric: tabular-nums`.

## 3. Colour Tokens
- **Canvas:** `#F1F3EF` (`--bg-canvas`)
- **Primary Surface:** `#FFFFFF` (`--bg-surface`)
- **Subtle Inset Surface:** `#F7F9F6` (`--bg-inset`)
- **Muted Sage Accent Surface:** `#DCE8E2` (`--bg-sage`)
- **Hairline Border:** `#DDE3DD` (`--border`)
- **Primary Ink & Action:** `#17221D` (`--text`, `--action-primary`)
- **Secondary Ink:** `#65736B` (`--muted`)
- **Amber Highlight:** `#E8AC29` (`--accent-amber`)
- **Official Teacher Confidence Bands:**
  - `>= 90%`: `#15803D` (text/stroke) / `#DCFCE7` (tint)
  - `70%–89%`: `#B45309` / `#FEF3C7`
  - `< 70%`: `#BE123C` / `#FFE4E6`
  - `No Data`: `#64748B` / `#F1F5F9`

## 4. Layout & Shell Architecture
- **Desktop (`>= 1024px`):** Fixed `84px` compact architectural navigation rail (ClassPulse mark, primary nav: Studio, Classrooms, Timetable, Reports, plus System Info) + fluid main workspace (`max-width: 1480px`) with a clean content header (engine pill, alerts trigger).
- **Tablet & Mobile (`< 1024px`):** Sidebar collapses into a slide-over navigation drawer with Escape/backdrop dismissal; grids stack cleanly at `320px`, `375px`, `390px`, `768px` without horizontal overflow.
- **Studio Workspace:** Asymmetric `1.9fr / 1fr` CSS Grid on desktop (`1440×900` fits source tabs, video stage, detection overview, and export actions above the fold), with a structured session timeline below.

## 5. Components, Accessibility & Motion
- **Elevation & Radii:** Surfaces use `1px solid var(--border)` and `14px` radius (`10px` for inputs/buttons, `999px` for segmented pills/badges). No heavy drop shadows, purple/neon gradients, or decorative eyebrows.
- **Dialogs & Feedback:** All confirmations, prompts, and notifications use accessible in-page `ConfirmDialog`, `InputDialog`, and `Toast` components—never native `alert()`, `confirm()`, or `prompt()`.
- **Accessibility:** WCAG AA text contrast (`>= 4.5:1`), visible `:focus-visible` rings, `>= 40px` touch targets, `aria-label` on icon buttons, and `@media (prefers-reduced-motion: reduce)` support.
- **Motion:** Subtle `160ms cubic-bezier(0.22, 1, 0.36, 1)` hover/focus/tab transitions only; zero interference with video playback or WebSocket inference.

# ClassPulse Studio 3.0 — UI Design System

## Design Tokens ([web/tokens.css](file:///Users/datalynx/Downloads/classpulse_starter/web/tokens.css))
- **Background (`--cp-bg`):** `#101113`
- **Surface (`--cp-surface`):** `#17191c` (`--cp-surface-2`: `#202328`, selected: `#1d251b`)
- **Primary Accent (`--cp-accent`):** `#c0ef80` (`--cp-accent-text`: `#18220c`)
- **Semantic Role Colors:**
  - Reviewed teaching role (`--cp-role-confirmed`): `#69d7a1`
  - Teacher candidate / uncertain (`--cp-role-candidate`): `#e5bc65`
  - Other person (`--cp-person-other`): `#78a9e8`
  - Danger (`--cp-danger`): `#ef7d7d`
- **Border & Muted Text:** `--cp-border: #292c31`, `--cp-muted: #9299a3`
- **Typography & Radius:** `'Inter', -apple-system, BlinkMacSystemFont, sans-serif` with `tabular-nums`, `8px` (`--cp-radius-sm`) and `12px` (`--cp-radius-md`), `150ms ease` transitions, no gradients or glassmorphism.

## Layout & Progressive Disclosure ([web/studio.html](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.html), [web/studio.css](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.css))
- Minimal header with `ClassPulse / Studio`, engine health dot, `Advanced console` (`/legacy`), and `About` modal.
- Three horizontally arranged source selectors (`Upload video`, `Live feed`, `Webcam`) using `role="radiogroup"` / `aria-checked`.
- Desktop workspace (`1fr 300px`): central `~75%` video preview stage + compact Detection Overview panel; stacks cleanly at `<= 960px` and `<= 570px` with zero horizontal overflow.

## Implemented UI States ([web/studio.js](file:///Users/datalynx/Downloads/classpulse_starter/web/studio.js))
`no_source`, `video_selected`, `uploading`, `authorization_required`, `validating`, `ready_for_analysis`, `processing`, `analysis_completed`, `connection_failed`, `camera_permission_denied`, `camera_disconnected`, `model_error`, `no_data`, `uncertain_teaching_role`.

# Storage Cleanup, Data Management Repair & Report Validation

**Checkpoint:** Continuing from `55b1bb6` on `main` (2026-12-19).

## 1. Root Causes Identified in Data & Storage Management

1. **Broken frontend CSRF call (`classpulse/static/js/admin_storage.js`):**
   - `reqJson()` called `api.csrfToken()`, which does not exist in `classpulse/static/js/api.js` (the actual method is `api.ensureCsrf()`). Every mutating action (`Clean Temp Files`, `+ Create Backup`, `Dry-Run Preview`, `Execute Selective Reset`, `Clear All Analysis Data`, `Factory Reset`) failed client-side before sending an HTTP request.
2. **Missing filesystem deletion in `execute_selective_reset()` (`classpulse/data_management.py`):**
   - Previously deleted PostgreSQL rows and estimated `outputs`/`recordings` disk sizes in preview, but never unlinked files inside `private-data/outputs/` or `private-data/recordings/uploads/`.
3. **Orphaned stale `RUNNING` rows blocking resets:**
   - Three abandoned `AnalysisSession` rows from 2026-12-14 and 2026-12-18 (`ecc8c760-...`, `74338a2f-...`, `8ba6da41-...`) caused `preview_selective_reset()` to report `blocked: true` and `execute_selective_reset()` to return HTTP 409 indefinitely.
4. **Recording deletion guard bug:**
   - `Recording` rows were only deleted when both `"recordings"` AND `"completed_sessions"` were selected together.

## 2. Repairs Implemented

- **`classpulse/data_management.py`:**
  - Added `_safe_delete_children()` with strict symlink and path-containment checks inside `allowed_root`.
  - Fixed `execute_selective_reset()` to actually delete files in `private-data/runtime/tmp`, `private-data/outputs`, and `private-data/recordings/uploads`, and report `deleted_rows`, `deleted_files`, `reclaimed_bytes`, and `failed_paths`.
  - Added `clear_all_analysis_data()` requiring confirmation phrase `"CLEAR ALL ANALYSIS DATA"`.
  - Extended `storage_overview()` to separate **ClassPulse Storage** (`recordings`, `outputs`, `external_testing`, `sources`, `processed`, `audits`, `models`, `reclaimable_operational_bytes`) from **Host Resources** (`disk_total`, `disk_used`, `disk_free`, `ram_total`, `ram_available`, `swap_used`).
- **`classpulse/api/data_management.py`:**
  - Added `POST /api/admin/storage/clear-analysis-data` (`require_super_admin` + `require_recent_auth`).
- **`classpulse/templates/admin_storage.html` & `classpulse/static/js/admin_storage.js`:**
  - Fixed `api.csrfToken()` → `api.ensureCsrf()`.
  - Added `Clear All Analysis Data` button and separate ClassPulse vs Host Resource KPIs.

## 3. Authorized One-Time Operational Cleanup Results

- **Pre-cleanup audit:** `private-data/audits/storage_cleanup_20261219_pre.json`
  - `observations`: `99,069` | `sessions`: `330` (`3` stale `RUNNING`) | `outputs`: `511` | `recordings`: `19`
  - `recordings_bytes`: `2,953,320,149` (`24` files) | `outputs_bytes`: `1,672,309,833` (`3,091` files)
  - `disk_free_gib`: `14.62 GiB` | PostgreSQL size: `183.37 MiB`
- **Executed cleanup:**
  - Marked 3 stale orphaned `RUNNING` rows as `FAILED`.
  - Deleted `99,069` observations, `330` sessions, `511` outputs, `4` lecture events, `19` recordings.
  - Deleted **`3,115` files**, reclaiming **`4,625,629,982` bytes (`4.31 GiB`)**, `failed_paths: []`.
- **Post-cleanup audit:** `private-data/audits/storage_cleanup_20261219_post.json`
  - `disk_free_gib`: **`18.92 GiB`** (`+4.30 GiB` physically freed).
  - PostgreSQL file size remained `183.37 MiB` (deleted rows become reusable dead tuples; `VACUUM FULL` is intentionally not run automatically on an active DB).
  - Preserved: `admin_users`, `classrooms`, `timetable_schedules`, `lecture_occurrences`, `security_audit_logs`, `artifacts/models` (`11.1 MB`), `private-data/external-testing` (`1.45 GB`), `private-data/sources` (`1.66 GB`), `private-data/processed` (`1.56 GB`), and `private-data/audits` (`647.8 MB`).

## 4. Verification

- **Playwright Chrome (`/admin/storage` across `1440x900`, `1280x800`, `768x1024`, `390x844`):**
  - `ADMIN_STORAGE_PLAYWRIGHT_OK preview= Dry-Run Preview: Scopes=temp_files · Running=0 · Reclaimable=0 B · Rows={} errors= 0 5xx= 0`
  - `401` verified for unauthenticated access to `/api/admin/storage`.
- **Combined Class Start & Early End Fixture (`tests/test_storage_and_combined_reports.py`):**
  - `09:00–09:55` (`3,300s`): arrives `09:08`, leaves `09:30`, returns `09:35`, leaves `09:48` → `LATE_START` (`480s` delay, `180s` beyond grace), `ENDED_EARLY_DID_NOT_RETURN` (`2,100s` presence, `1,200s` absence, `300s` temp absence, `420s` final early departure, `63.64%` supported ratio).
- **Pyright:** `0` errors, `0` warnings across `136` files.
- **Full `pytest` with MediaMTX + FFmpeg RTSP:** `292 passed, 10 subtests passed, 0 failed` (`52.45s`).

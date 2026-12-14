# Studio 3.2 QA — 2026-12-14

## Actual application

Initial clean HEAD 5e591bf; PostgreSQL revision 0001 verified using live SQL and port8000 health. No database reset or historical import occurred. QA used classpulse_test at port8001 before production port8000. These servers were sequential, preserving the single-worker lease.

Approved existing MIT OCW development clip mit_a1.mp4 (60.0266s,480x360,29.920 FPS) was uploaded through multipart API with permitted_local_test=true, validated through the API, then selected in Chrome. The native Choose-video picker/confirmation sequence was not repeated end-to-end in this pass. Actual prior failed WhatsApp upload was inspected in the browser: its checksum remains previously restricted; UI now reports restriction rather than connection failure.

Live Chrome QA session 105e483b-11ae-4b07-bda0-f957c17634fc displayed real annotated frames while RUNNING: 135 frames/45% at26.93s and173/58% at34.73s, with moving yellow boxes, T0017 and changing role states. Completed300 samples. Report drawer recording metadata/counts/timeline/evidence matched saved observations. PDF,CSV,JSON HTTP downloads all returned200. A browser download-event wait timed out; browser-managed downloaded-file receipt is not verified. Annotated export reused observations and wrote1796 frames at480x360 and29.920 FPS.

Final port8000 fast session20b46a4e-6633-42ea-835d-07b12fd6310a displayed117 frames/39%, then243/81%, completed300/100%, and automatically produced annotated MP4 and report. Toggle to original and completed annotated playback worked; Chrome loaded duration60.026634s with no media error. Reload retained validated recording and completed session in Previous analyses. Browser console error inspection returned[] before completion. Seeking/fullscreen controls exist but a complete manual seek/fullscreen pass was not performed.

Desktop and375px mobile screenshots are saved under private-data/studio32/screenshots (qa-active.jpg,qa-mobile.jpg,qa-report.jpg,production-active.jpg,production-playback.jpg).

## Checks

Focused final contract/progressive/temporal/role/annotation run:41 passed,3 subtests passed. Broader vision run by backend agent:53 passed,1 obsolete calibration API assertion deselected,6 subtests passed. Tests cover bounded renderer, same-source timestamps, disconnected preview retaining observations, stop cancellation, model failure, PostgreSQL error and restricted checksum. Live corruption/model-failure/browser-disconnect scenarios were tested at component level, not all driven through Chrome. Old Operations Console tests remain incompatible as recorded in Studio3.1 QA.

JavaScript syntax, Python compilation, git diff whitespace and Alembic drift checks pass. Existing schema JSONB snapshots/output refs support reports without a new migration; videos/JPEGs/PDFs remain local files. No SQLite fallback.

## Limits

Report generation explicitly refuses more than20,000 observations until pagination is implemented. No independent ground-truth labels could be audited, so fresh proficiency is Not independently evaluated. Efficiency uses ten-second development clips, single runs, cold-order bias and local subscriber delivery, not browser paint latency. System pressure measured as a host snapshot, not continuous profiling. No pause/resume. Sampled detections are not continuous full-source-FPS neural measurements. Original audio is not guaranteed in rendered exports. Runtime source-frame-index persistence was corrected to decode index for new sessions; earlier QA rows predate that correction.

The final acceptance matrix is partially verified: progressive visualization/report/export and persistence were exercised, but the untested browser operations above must not be reported as passed.

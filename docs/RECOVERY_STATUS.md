# ClassPulse recovery status

**8 December 2026 · Work Package A passed on generated video · Competition submission on hold.** The application accepted a validated recording by ID, ran the registered E02 checkpoint on MPS and saved a final lecture summary. The full schedule determined the denominator. A separate scripted test confirmed that an on-time arrival produces no immediate Class Start exception.

The starting revision was `e688811`. The historical [project audit](COMPLETE_PROJECT_AUDIT.md) records the findings at that revision. Local implementation commit `37de2b1` contains the code, tests, generated acceptance runner and [operator instructions](../README.md#3-recorded-video-baseline). The organizer's seven-page brief governs the timing and exception decisions. This work covers one operator-started class at a time. Multi-class live operation, browser acceptance and accuracy on independent institutional footage remain open.

## Verification record

| Check | Execution and observed result |
|---|---|
| V1 · Complete software regressions | Ran `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v` with the project environment against an isolated copy of the final application, tests and selected checkpoint. **214 ran, 214 passed, 0 failed, 0 skipped**, in 3.717 s. The original 206 cases remain, with 8 additional cases. Legacy cases now use catalog-issued IDs and assigned occurrences. The incorrect expectation of an on-time exception was updated against the brief. The correction case still checks the withdrawn revision of a previously issued exception. |
| V2 · Real HTTP, media and MPS | Ran `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m ml.verify_package_a --device mps`. The temporary library generated a two-second blank H.264 MP4. Validation and full playback succeeded (HTTP 200, digest matched). A request for bytes 16–95 returned HTTP 206 with the exact 80 bytes. Starting monitoring by recording and occurrence ID returned **HTTP 202**. Session `63f27507-9e2d-4b8c-8334-b7eced8b5efe` reported a running update at lecture second 15, processed four sampled frames on actual device `mps`, then reached COMPLETED. |
| V3 · Schedule and persistence | In V2, the clip began 15 seconds into a 09:00–09:30 occurrence. The worker and SQLite-backed final report both returned **1,800 seconds**. The worker accounted for 2 seconds unknown and 1,798 seconds without data. Present, inferred and absent were all zero. The report history endpoint returned the stored final revision. V1 also checked on-time 30- and 45-minute scripted occurrences, late/not-attended behavior, corrected arrival, positive and negative clip offsets, and immutable occurrence IDs. |
| V4 · Independent CLI run | Ran the production `classpulse.infer` entry point in a separate process with a generated recording ID, a 20-minute occurrence, explicit +60 s offset and `--device cpu`. It completed with actual device `cpu`, E02, four sampled frames and a 1,200-second denominator (2 unknown, 1,198 without data). Operator command with local IDs appears in the README. |
| V5 · Access denials and lifecycle | V1 exercised missing lecture permission, an expired grant, unreviewed institutional sources, exam classification, changed and unvalidated files, upload impersonation and legacy path rejection. A mid-session revocation produced FAILED without a completed summary. Denial cases used synthetic files and temporary review records. |
| V6 · Frontend and checkpoint | Both dashboard and guide inline scripts passed `node --check`. The selected checkpoint SHA-256 matched `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. Browser interaction was **not run** because the browser denied the isolated loopback origin before rendering. V2 verified the underlying HTTP bytes, start, progress and report retrieval. |

The real runs used the registered `teacher_yolo11n_E02_recovered_v1`. Blank pixels exercise decoding, model execution, timing and persistence. Teacher identification, classroom accuracy and real punctuality require separate evidence. The generated HTTP gate uses disposable local storage and reads the persisted history before cleanup. It can be repeated without the college recording.

## Finding register

“Verified fix” applies to the specific Package A acceptance contract. For unchanged items, the historical audit at `e688811` is the evidence of record. No new command, artifact, change or commit is attributed to those items. Package letters identify the owner of remaining work.

| Finding | Status | Changed files or earlier evidence | Verification and commit | Remaining risk or dependency |
|---|---|---|---|---|
| F01 · Recording to neural monitoring | VERIFIED FIX | recordings.py, monitor.py, infer.py, registry.py, server.py, web/index.html, ml/verify_package_a.py | V2–V4, V6 · `37de2b1` | Generated HTTP session completed. Operator browser walkthrough and field accuracy remain outstanding. |
| F02 · Scheduled lecture denominator and worker assignment | VERIFIED FIX | occurrences.py, server.py, monitor.py, infer.py, session.py, web/index.html | V1–V4 · `37de2b1` | Immutable dated occurrence supplies the full duration and source. One manual worker; concurrent classes can remain unmonitored. Full scheduler and live capacity qualification remain open. |
| F03 · Independent test and negative coverage | EXTERNAL BLOCK | Historical split assessment | Audit | Approved held-out recordings, genuine negatives and independent adjudication required. |
| F04 · Teacher/student role errors | OPEN | Historical model and role assessments | Audit | Needs adjudicated role-confusion cases, including student presenters, before a new profile can be qualified. |
| F05 · Raw detector output and reliable absence | DEFERRED | Historical frame/absence probe | Audit | B. Define raw score and negative-evidence contract; field reliability pending. |
| F06 · Observation and event timing | IN PROGRESS | occurrences.py, infer.py, monitor.py, tests/test_inference_optimization.py | V1–V4 · `37de2b1` | Explicit clip alignment and clipping implemented. B still needs witnessed crossing, first observation and confirmation-time semantics. |
| F07 · On-time exception suppression | VERIFIED FIX | policy.py, reporting.py, session.py, tests/test_sprint.py, tests/test_recording_playback.py | V1, V3 · `37de2b1` | On-time status goes to the summary. Late and confirmed not-attended still trigger exceptions; correcting a late arrival preserves revision history. Real event accuracy remains pending. |
| F08 · Complete reports and exports | DEFERRED | Historical export probe | Audit | B. Package A persists the denominator and ratio; full official field coverage and parity across export formats remain open. |
| F09 · Saved event evidence | DEFERRED | Historical evidence review | Audit | B. Authorized pixel retention, retrieval, timestamps, digest and revocation required. |
| F10 · Upload resource bounds | DEFERRED | Historical upload review | Audit | D. Bound request streams and concurrent disk reservations. |
| F11 · Shared source authorization | VERIFIED FIX | recording_authorization.py, recordings.py, infer.py, monitor.py, server.py, tests/test_recording_playback.py | V1, V2, V4, V5 · `37de2b1` | Both entry points use the same local purpose, classification, digest and validity checks. Local reviewer and protected storage remain trusted. College lecture-analysis scope is unresolved. |
| F12 · Real-time and memory capacity | DEFERRED | Historical M6 evidence | Audit | D. Sustained M2/8 GiB, overload and live-source testing remain open. |
| F13 · Submission rights and package | EXTERNAL BLOCK | Historical permissions audit; private source documents located | Scope review below; no public grant or release artifact | Need purpose-specific institutional clearance, model/data reuse and distribution rights, and organizer delivery terms. |
| F14 · Training and recovery lineage | DEFERRED | Historical E02 recovery records | Audit | D. Recovered weights have a known digest; full original run lineage remains uncertain. |
| F15 · Evaluation screen and benchmark alignment | DEFERRED | Historical screen/runner comparison | Audit | D. Current gate is versioned separately. Historical M6 and dashboard metrics still require reconciliation. |
| F16 · Clean-machine reproducibility | DEFERRED | Historical dependencies and architecture review | Audit | D. Dependency constraints and clean-machine verification pending. |
| F17 · Operator interface and accessibility | DEFERRED | Historical UI review | Audit | C. Open in Monitor is wired for F01; complete rendered, keyboard and responsive walkthrough still outstanding. |
| F18 · Session history and SQLite reads | DEFERRED | Historical history/locking review | Audit | B. Session indexing, failed/no-exception retrieval and read transaction behavior remain open. |
| F19 · Exam-hall diagnostics | DEFERRED | Historical exam workflow review | Audit | C. Requires a separately scoped diagnostic, permissions and task-specific labels. Exam sources are excluded from lecture runs. |
| F20 · File retention and duplicates | DEFERRED | Historical inventory | Audit | D. Artifact indexing and owner retention decisions pending. |
| F21 · Selective accuracy and coverage | DEFERRED | Historical abstention probe | Audit | D. Publish coverage, raw outcomes and all-frame denominator; field scores need F03. |
| F22 · Stale UI state after failure | DEFERRED | Historical source-switch review | Audit | C. Requires a rendered successful-to-failed source transition test and a complete state reset. |

## College authorization evidence

Five existing governance files from the prior ClassPulse project were copied into the ignored, local `private-data/recording-authorizations/imported-review/` folder. These are the university authorization and invitation PDFs, the institutional authorization record, recording metadata and dataset permissions. Both PDF digests matched the prior governance record. The recovered scope records local sample inspection, frame extraction and annotation. The available records leave the single-lecture versus exam classification, trusted capture alignment and applicable lecture attendance/reporting grant unresolved.

The import is review material. No active recording-specific lecture grant was issued. A designated reviewer must establish the specific source, permitted purposes, validity and recording kind against the original evidence. A dated timetable assignment and known capture alignment are also required for a lecture run. The college video was neither opened nor decoded. The private documents are excluded from the local commits.

## Outstanding browser acceptance

Using only a generated fixture in an isolated local instance:

1. Generate the blank MP4 and start the loopback dashboard using the README commands.
2. Open Recordings, refresh, validate the generated ID, then preview, play and seek.
3. Save the README's dated 30-minute timetable entry using that recording ID and the explicit +15-second offset.
4. Choose **Open in Monitor**, verify the assigned occurrence, select the E02 model and MPS, then start. Check the source, reported device, lifecycle and sampled frame updates.
5. Open Reports and inspect the final 1,800-second summary and uncovered time. In a separate on-time scripted occurrence confirm the summary records arrival and no immediate Class Start exception appears.

Browser sign-off and institutional field qualification remain outstanding. Package B has not started.

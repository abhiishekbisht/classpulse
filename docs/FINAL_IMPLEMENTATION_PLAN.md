# ClassPulse AI — Canonical Teacher Tracking, Unified Presence Engine and Production Benchmark Repair

Act as a principal computer vision engineer, multi-object tracking specialist, temporal video analytics engineer, PostgreSQL engineer and software reliability architect.

Continue from the latest actual repository state.

An independent source-code audit of tracking.py, fusion.py, punctuality.py, session.py, monitor.py, analysis_report.py, run_36video_benchmark.py and the Hybrid G3 evaluation archive has identified concrete implementation defects.

The primary objective is correct physical teacher tracking, prevention of teacher-to-student identity transfers, accurate presence duration and genuinely valid persistent reports.

Do not perform another speculative model-training experiment, frontend redesign or arbitrary confidence-threshold reduction.

Preserve all existing model weights, recovery checkpoints, authorized recordings, historical reports and the current Hybrid G3 baseline.

## Phase 1 — Create a recoverable checkpoint

Record the actual current Git commit and running application configuration.

Create a recovery branch.

Read the official ClassPulse Detailed Problem and Requirements PDF.

Inspect existing regression tests and BASELINE_EVALUATION_REPORT.md.

Preserve all previous evaluation artifacts.

## Phase 2 — Repair the benchmark persistence defect first

The benchmark currently constructs Session without StudioSessionPersistence or DetectionStore.

Session therefore defaults to _SessionPersistence and _InMemoryDetectionStore.

The benchmark then calls repo.create_analysis(sess.id, None, ...) and generate_report(), which reads persisted database observations.

This explains why all 35 previous benchmark CSVs contained only headers and reports showed zero observations.

Fix this architecture.

Extract a shared production session factory used by both Monitor.start() and the benchmark runner.

The factory must consistently configure:

- Selected neural model and checksum.
- Generic-person detector.
- Inference profile.
- Actual sampling configuration.
- Tracking configuration.
- Role intelligence.
- Calibration where applicable.
- Persistent observation store.
- Persistent session ledger.
- Recording identifier.
- Source metadata.
- Report lifecycle.

Register every benchmark video as an actual authorized recording.

Associate the correct recording ID with the analysis session.

Persist every sampled observation through the same storage mechanism used by Studio.

Do not create an incomplete parallel inference pipeline.

Keep lightweight benchmark callbacks for metrics collection where appropriate, but never allow them to replace authoritative persistence.

## Phase 3 — Enforce benchmark and production parity

The current benchmark uses preserve_teacher_candidates=False for Hybrid G3 while production uses True.

The benchmark also omits several model and performance configuration fields.

Resolve all configuration differences.

For equivalent tests, the benchmark and production application must use identical:

- Model weights.
- Confidence thresholds.
- NMS.
- Candidate preservation.
- Generic-person detector settings.
- Tracking.
- Role-selection logic.
- Temporal rules.
- Effective observation FPS.

Support explicit benchmark sampling configurations.

Do not silently run long recordings at 2 FPS when claiming equivalence to 5 FPS production monitoring.

Distinguish actual model execution throughput from observation sampling FPS.

## Phase 4 — Fix benchmark resume integrity

The existing resume mechanism skips completed recordings using only the video SHA-256 checksum.

Replace this with a reproducible evaluation identity that includes:

- Original video checksum.
- Model weight checksum.
- Inference configuration checksum.
- Tracking configuration checksum.
- Role configuration checksum.
- Temporal policy version.
- Application implementation version.
- Ground-truth version where applicable.

Reuse completed results only when all relevant configuration identities match and artifacts pass validation.

Do not accidentally reuse Hybrid G2 results during a Hybrid G3 or corrected-pipeline evaluation.

Record failures explicitly and continue with the remaining videos.

Do not silently skip unreadable recordings.

## Phase 5 — Separate person confidence from teacher confidence

In session.py, unmatched people are currently converted using:

Detection(t, p.box, 0., p.track_id, role="person")

This discards their genuine person-detection confidence before ByteTrack.

Do not simply replace zero with person confidence everywhere because other logic interprets positive confidence as teacher-role evidence.

Introduce separate explicit fields for:

- Physical-person detection confidence.
- Current teacher-model confidence.
- Teacher-role eligibility.
- Teacher-role history.
- Current physical-person observation availability.
- Tracking association quality.

Feed genuine person-detection confidence into physical-person tracking.

Feed genuine E02 confidence into teacher-role evaluation.

Never interpret generic person confidence as proof that the person is a teacher.

Preserve compatibility through explicit schema adapters where necessary.

## Phase 6 — Establish one canonical physical-person track

Do not track teacher_candidate and person as fundamentally different physical identities.

A person must retain the same canonical session-local identity when the semantic detector changes its classification.

Combine teacher and generic-person evidence using one-to-one association.

Prevent duplicate physical tracks for the same person.

Allow a previously confirmed teacher to continue using reliable generic-person observations when E02 temporarily misses.

Ensure generic-person tracks do not acquire the teacher role without genuine teaching-role evidence.

Fix the previously reproduced generic-person fragmentation bug.

Preserve anonymous session-local tracking without facial recognition or persistent biometric identifiers.

## Phase 7 — Fix unsafe backend-ID association

The existing TrackManager can associate spatially incompatible detections solely because same_backend is true.

A matching ByteTrack ID must never override all spatial and motion compatibility safeguards.

Add regression coverage for:

- Box (0,0,30,80) at timestamp 0 with backend ID bt-1.
- Box (500,0,530,80) at timestamp 0.2 with the same backend ID.

These must not automatically become the same physical-person track.

Validate:

- Motion prediction.
- Spatial displacement.
- Bounding-box compatibility.
- Observation freshness.
- Tracker epoch.
- Backend ID reuse.
- Camera interruption.
- Reassociation ambiguity.

Use deterministic one-to-one assignment with explicit unmatched states.

Do not retire valid tracks merely because another detection has multiple possible associations.

## Phase 8 — Implement persistent primary teacher association

Inspect intelligence.py and its actual TeacherIntelligence.update(), reset_role(), invalidate() and support_start() logic.

The existing session resets teacher-role information when decision.status is unknown_competing_candidates.

It also clears latest_track and last_direct when candidates exist but no candidate is selected.

These paths can unnecessarily destroy established teacher continuity.

Introduce a persistent primary teacher lifecycle:

- Searching.
- Acquiring.
- Confirmed.
- Tracking.
- Occluded.
- Recovering.
- Uncertain.
- Departed.

Once the actual teacher has been reliably confirmed, another candidate receiving higher neural confidence must not automatically replace that teacher.

Competing candidates should remain internal.

If the primary teacher is temporarily lost, enter bounded recovery or uncertainty rather than immediately assigning the role to another person.

Require reliable evidence before changing the primary teacher association.

Do not permanently lock a numeric ByteTrack ID.

## Phase 9 — Prevent stale-track presence inflation

The current session can retrieve selected tracks from tracker.tracks when they are not present in the current tracked observations.

It then derives detected from selected is not None.

Audit this path.

Separate:

- Current direct teacher-model observation.
- Current reliable physical-person observation.
- Historical track retention.
- Motion-predicted position.
- Temporarily inferred presence.

Do not refresh last_direct using a historical track without a current direct observation.

Do not report stale bounding boxes as current neural detections.

Do not count prolonged unsupported track retention as confirmed presence.

Use bounded evidence-supported recovery.

## Phase 10 — Create one canonical observation schema

The current application has inconsistent decisions in:

- Published frame.teacher_present.
- Saved observation.teacher_present.
- role_confirmed.
- observation_state.
- Report-generated timeline.
- PunctualityStateMachine.

Define one authoritative observation contract.

Include genuine current neural confidence, actual person confidence, primary teacher identity, current observation availability, temporal presence state, presence basis and camera health.

Keep official raw neural detection fields separate from tracking-supported temporal presence.

Ensure the highest displayed teacher confidence belongs to the appropriate displayed teacher bounding box, not an unrelated competing candidate.

Ensure Studio playback, live monitoring, evidence rendering and persisted observations use timestamp-aligned canonical records.

Do not merely debounce the YES/NO frontend display.

## Phase 11 — Implement one authoritative temporal interval ledger

Use the temporal engine as the single source of truth.

Support:

- Confirmed presence.
- Validated tracking-supported presence.
- Uncertain.
- Confirmed absence.
- No Data.

Define explicitly how validated inferred intervals contribute to official presence calculations.

Do not silently include unsupported inferred time.

Store evidence provenance and confidence separately.

Persist final non-overlapping temporal intervals.

All report calculations must consume the same intervals.

Do not independently reconstruct physical presence from role_confirmed alone.

Preserve retrospective corrections where genuine evidence supports them.

## Phase 12 — Fix analysis_report.py

The current observation_timeline() ignores observation_state and derives its state from role_confirmed.

Independent execution demonstrated that a row with observation_state=absent and role_confirmed=True becomes model_supported_role.

It also converts inferred and confirmed-absent states into uncertain.

Fix this by consuming the authoritative temporal interval ledger.

Ensure:

- Confirmed absence remains absence.
- Validated tracking-supported presence is handled consistently.
- Uncertainty remains uncertainty.
- No Data remains separate.
- Recorded teacher role does not automatically establish physical classroom presence.
- Timeline and scalar durations reconcile.

Do not use a Boolean role confirmation field as the sole temporal presence authority.

## Phase 13 — Fix actual sampling-period accounting

Monitor.recording() computes stride and adjusts session.period using actual native FPS.

The benchmark currently derives a nominal sampling period without applying the equivalent effective interval.

analysis_report.py uses a configured sampling FPS rather than the actual interval.

This can create artificial No Data gaps.

Record:

- Native source FPS.
- Requested observation FPS.
- Actual sampling stride.
- Effective observation period.
- Actual source timestamps.
- Intentionally skipped frames.
- Genuine source interruptions.

Use actual timestamp precision.

Do not classify intentionally unsampled intervals as camera outages.

Handle real missing footage separately.

Preserve the exact 720-second controlled presence calculation.

## Phase 14 — Consolidate scheduled punctuality logic

Audit all callers of LecturePunctualityEngine and PunctualityStateMachine.

The latter contains an additional neural-confidence gate that can override tracking-supported teacher presence.

Remove duplicated contradictory attendance decisions.

Use the canonical temporal presence state.

Ensure a confirmed teacher moving outside the teaching zone does not automatically become uncertain.

Verify that arrival timestamps are linked to the person ultimately established as teacher.

Preserve all qualifying early-departure events even when the teacher returns.

Keep actual event time, confirmation time and report-generation time separate.

Preserve official rules:

- Arrival within five minutes: Started on time.
- Arrival after five and within fifteen minutes: Late start.
- No teacher in the first fifteen minutes with adequate evidence: Not attended.
- Confirmed departure earlier than five minutes before scheduled end: Ended early.
- Return does not erase early departure.
- At least 75% presence satisfies the criterion.
- Missing footage is No Data.

Verify recorded-video scheduling offsets are applied exactly once.

Do not ignore recording_offset_seconds or double-apply it.

Verify actual uploaded scheduled-lecture finalization and report persistence.

## Phase 15 — Fix silent failure paths

The scheduled observation callback in monitor.py catches all exceptions and silently passes.

Replace this with structured error logging and explicit monitoring-health reporting.

Do not allow punctuality processing to fail invisibly while video inference appears successful.

The session detection flush also clears its batch after OSError.

Implement appropriate retry or explicit persistence failure handling.

Never silently discard observations and then mark the session report ready.

Audit report-generation failures, interrupted finalization and recovery.

## Phase 16 — Validate all report artifacts before completion

A successful file write or HTTP 200 response does not establish report validity.

Before marking an analysis report ready, verify:

- Correct session ID.
- Correct actual recording filename.
- Correct source metadata.
- Correct model profile and configuration.
- Correct observation count.
- Nonzero observations for successfully analyzed footage.
- CSV row count equals persisted observation count.
- JSON summary agrees with persisted observations.
- Timeline reconciles with actual duration.
- Present, absent, uncertain and No Data totals reconcile.
- All expected artifacts exist.
- No invalid source attribution.

For a recorded video with a missing recording relationship, report an explicit data-integrity failure instead of labelling it Live webcam.

Preserve legitimate live-camera reports.

Use a validated finalization transaction or equivalent robust readiness mechanism.

## Phase 17 — Correct PDF presentation

The existing PDF timeline uses timeline[:80] and imposes a fixed minimum segment width.

Replace this with a duration-proportional representation of the entire recording.

Coalesce adjacent intervals with equivalent states.

If necessary, render the complete timeline as vector drawing or properly aggregated graphical data.

Do not truncate the timeline to its first 80 intervals.

Calculate monitoring coverage from duration, not merely the percentage of valid observation rows.

Show confirmed presence, absence, uncertainty and No Data separately.

Correct the lecture punctuality field mappings.

Ensure PDF, JSON, CSV and website display identical authoritative results.

Preserve the existing clean design.

## Phase 18 — Audit deferred completion

Session currently creates its final lecture summary only during publication when phase is COMPLETED.

Production uses defer_completion=True, causing the final publication to occur in FINALIZING.

Inspect whether finalize_completion() bypasses creation and persistence of the final lecture summary.

Ensure final summaries are generated exactly once from authoritative final intervals.

Persist the summary before exposing report_ready=True.

Do not introduce duplicate reports.

## Phase 19 — Preserve historical report integrity

Keep all existing recovered historical reports.

Identify the 35 invalid benchmark report sets.

Mark their integrity status without fabricating missing observations.

Do not silently overwrite them.

If their original observations were never persisted, rerun the corresponding genuine recordings.

Maintain report versions.

Preserve pagination, search, Studio reopen links and report exports.

## Phase 20 — Correct Day25 and Mar31 tracking

Use genuine original footage for:

- Day25_CamD_1.mp4.
- Mar31_CamD_1_Credits.mp4.

Inspect Day25 at:

- 260.06–263.66 seconds.
- 453.45–454.85 seconds.

Review whether the previously observed alternating track IDs correspond to physical identity switches or track fragmentation.

Measure:

- Incorrect teacher-role transfers.
- Wrong-person tracking duration.
- Track fragmentation.
- Teacher recognition delay.
- Presence-duration error.
- False presence duration.
- False absence duration.

Do not hardcode expected presence percentages.

Do not assume that 90% predicted presence means 90% model accuracy.

## Phase 21 — Add regression tests for confirmed defects

Mandatory tests:

1. Backend ID cannot override physically incompatible motion.
2. Stationary generic person maintains canonical track identity.
3. Teacher-to-person semantic changes preserve physical track identity.
4. A competing student cannot steal the established teacher role.
5. Teacher-model confidence reduction does not automatically terminate supported presence.
6. Stale track retention is not treated as current detection.
7. Confirmed absence cannot become presence during report export.
8. Validated tracking-supported presence retains its intended temporal classification.
9. Actual regular sampling does not create artificial No Data.
10. Genuine missing footage remains No Data.
11. Benchmark observations persist in PostgreSQL-backed storage.
12. Benchmark reports contain correct recorded source metadata.
13. Empty benchmark observations prevent successful finalization.
14. Changed model or configuration prevents incorrect resume reuse.
15. PDF timeline represents the complete recording.
16. Historical report recovery remains idempotent.
17. Exact 720-second temporal regression remains correct.
18. Early-departure history remains intact after return.
19. Report-generation failures remain visible.
20. Production and benchmark configuration parity.

Preserve existing valid tests.

## Phase 22 — Rerun the actual 35-video benchmark

After repairing persistence and passing targeted regression tests, rerun the complete collection.

Do not reuse invalid previous reports as completed evaluations.

Use the same production factory as Studio.

Use 5 FPS provisionally for long-video testing, subject to measured accuracy and actual throughput.

Persist every observation and every completed report.

Record actual artifact validation results.

Review the existing 420 human-annotation tasks.

Do not fabricate labels or mark unreviewed frames as verified.

Measure actual precision, recall, F1 and temporal errors only where genuine ground truth exists.

## Phase 23 — Complete sustained live monitoring

Use an authorized non-MIT classroom recording through real-time-paced MediaMTX and FFmpeg.

Complete at least one uninterrupted 30-minute session.

Verify:

- Correct primary teacher retention.
- Actual effective FPS.
- Correct live presence calculations.
- Actual departure and return handling.
- Camera interruptions.
- Mid-lecture exception report persistence.
- Final report persistence.
- Report retrieval after restart.
- Bounded memory usage.

Use real scheduling metadata or explicitly labelled simulated schedules.

## Phase 24 — Produce corrected evaluation artifacts

Generate a validated evaluation ZIP containing:

- Actual benchmark manifest.
- Benchmark results.
- Valid per-video observations.csv.
- Valid per-video report.json.
- Valid per-video report.pdf.
- Model configuration.
- Configuration checksums.
- Ground-truth review status.
- Authorized failure evidence.
- intelligence.py.
- tracking.py.
- fusion.py.
- session.py.
- monitor.py.
- punctuality.py.
- analysis_report.py.
- run_36video_benchmark.py.
- Full regression results.
- Updated evaluation documentation.

Exclude credentials, private environment files, session tokens and unauthorized footage.

Verify the archive contents before announcing completion.

## Final acceptance

Provide exact root causes, changed files, executed regression results, genuine benchmark observation counts, valid report counts, tracking failure measurements, actual accuracy where ground truth is available and remaining limitations.

Do not claim completion based solely on file existence, predicted presence percentages or passing unit tests.

Do not push remotely without authorization.

Begin with the confirmed benchmark persistence defect, then repair the physical-person tracking architecture and consolidate temporal presence accounting.

The final objective is one reliable teacher identity, one canonical observation contract, one authoritative temporal engine and one consistent production reporting pipeline.
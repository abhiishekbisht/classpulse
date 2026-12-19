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
---

# Follow-up implementation brief

# CLASSPULSE — FINAL INTELLIGENCE, AUTOMATED MONITORING, REPORTING AND PRODUCTION READINESS IMPLEMENTATION

## 1. Primary objective

Continue developing the existing ClassPulse Teacher Presence and Monitoring System from the current repository state.

Latest reported local commit:

`6f01cd0`

Branch:

`main`

Project directory:

`/Users/datalynx/Downloads/classpulse_starter`

The project already contains substantial backend, frontend, computer vision, tracking, reporting, timetable, authentication and storage-management functionality.

Do not rebuild the application from scratch.

The primary objective is to make ClassPulse a reliable, automated classroom teacher-presence monitoring system capable of:

- Detecting the likely lecturer among multiple classroom occupants.
- Maintaining teacher-role continuity throughout a lecture.
- Estimating teacher arrival and departure.
- Detecting temporary absence and return.
- Calculating actual presence duration.
- Applying timetable and institutional grace-period policies.
- Automatically generating Class Start Reports.
- Automatically generating Early End Reports.
- Monitoring live classroom camera streams.
- Processing recorded classroom videos.
- Managing institutional schedules.
- Producing secure, evidence-supported reports.
- Operating reliably within the available hardware constraints.

Continue actual implementation rather than only producing recommendations or another implementation plan.

---

## 2. Mandatory user constraints

The user has explicitly decided not to perform manual annotation.

Therefore:

- Do not require manual bounding-box annotation.
- Do not require manual temporal interval annotation.
- Do not stop implementation because human-reviewed labels are unavailable.
- Preserve the existing annotation tools as optional functionality.
- Use compatible pretrained models, existing legitimately labeled datasets, automated pseudo-labeling and contextual inference where justified.
- Do not fabricate human-verified labels.
- Do not automatically mark pseudo-labels as human-verified.
- Do not claim independently verified college CCTV accuracy without suitable independent ground truth.

Distinguish genuine engineering improvements from unverified accuracy assumptions.

The system must continue functioning when teacher identity cannot be independently established.

Do not introduce facial recognition, biometric identification or covert identity tracking.

---

## 3. Development hardware and environment

The development machine is:

- Apple MacBook M2.
- 8 GB unified memory.
- 256 GB storage.
- macOS.
- Existing Python virtual environment.
- Existing PostgreSQL database.
- Existing local FastAPI application.
- Existing frontend and static assets.
- Existing YOLO and ByteTrack pipeline.
- Existing MediaMTX and FFmpeg RTSP test fixture.

Optimize for this environment.

Avoid unnecessary heavyweight dependencies, duplicate datasets, repeated model downloads and unbounded inference workloads.

Do not assume that CUDA is available.

Inspect actual CPU, MPS and supported acceleration capabilities.

Preserve production disk-reserve safeguards.

---

## 4. Recover complete repository context

Before modifying code, inspect:

- Git status.
- Current branch.
- Recent Git commits.
- Uncommitted changes.
- `docs/IMPLEMENTATION_PROGRESS.md`.
- `docs/FINAL_IMPLEMENTATION_PLAN.md`, if present.
- `docs/CODE_QUALITY_REPORT.md`, if present.
- `docs/ANNOTATION_USER_GUIDE.md`.
- Existing architecture documentation.
- Existing model manifests.
- Dataset manifests.
- Configuration files.
- Database schema and migrations.
- API routers.
- Frontend pages and scripts.
- Existing tests.
- Benchmark artifacts.
- Current running processes.
- Current storage utilization.

Reconcile the current repository with the latest reported implementation.

Do not assume that the absence of a feature from this prompt means it has not been implemented.

For every requested capability, determine whether it is:

- Already implemented and verified.
- Implemented but incomplete.
- Implemented but defective.
- Missing.
- Blocked by an external dependency.

Reuse verified existing functionality.

Do not duplicate working modules.

Do not revert unrelated changes.

---

## 5. Preserve the verified regression baseline

Latest reported verification:

- 264 pytest tests passed.
- 10 subtests passed.
- Zero failed tests.
- Live MediaMTX and FFmpeg RTSP integration passed.
- JavaScript syntax checks passed.
- Python compileall passed.
- Reports browser verification passed across four viewports.
- Secure report exports verified.
- Canonical Class Start and Early End tests passed.

Preserve all existing functionality unless a demonstrated defect requires correction.

The following canonical examples must remain valid:

### Example A

Scheduled lecture duration: 3,300 seconds.

Actual teacher presence: 2,580 seconds.

Actual absence: 720 seconds.

Grace periods must not inflate actual presence.

### Example B

Scheduled lecture: 09:00–09:55.

Teacher leaves at 09:41.

Teacher returns at 09:48.

Teacher remains until 09:55.

Expected:

- Temporary absence: 420 seconds.
- Final early departure: 0 seconds.
- Presence: 2,880 seconds, assuming confirmed presence throughout all remaining intervals.
- Scheduled duration: 3,300 seconds.

---

# PHASE A — COMPLETE ARCHITECTURE AND DEFECT AUDIT

## 6. Audit the complete monitoring data flow

Trace the actual system from:

Camera or uploaded video → frame decoding → person detection → physical tracking → teacher-role inference → temporal state → canonical presence intervals → timetable association → exception events → database → report generation → frontend → export.

Identify:

- Duplicate calculations.
- Inconsistent confidence thresholds.
- Conflicting state machines.
- Timestamp conversions.
- Frame-count-based duration calculations.
- Stale-track accounting.
- Incorrect teacher-role inheritance.
- Missing evidence.
- Duplicate report generation.
- Frontend calculations that disagree with backend results.
- Incorrect database associations.
- Unbounded queues.
- Memory leaks.
- Storage leaks.
- Unhandled API errors.
- Authentication and authorization gaps.

Create a concise architecture audit document.

Prioritize actual defects over cosmetic refactoring.

---

## 7. Reproduce known real-world detection weaknesses

Use the existing authorized college CCTV recordings and historical benchmark artifacts.

Known Day25 results:

- Source duration: approximately 481.15 seconds.
- Baseline predicted presence: 435.43 seconds.
- Revised confirmed presence: 333.93 seconds.
- Revised inferred presence: approximately 23.82 seconds.
- Revised combined presence: approximately 357.76 seconds.
- Unknown duration increased from 45.71 to 123.39 seconds.

Known Mar31 results:

- Source duration: approximately 337.60 seconds.
- Baseline predicted presence: 305.30 seconds.
- Revised confirmed presence: 254.45 seconds.
- Revised inferred presence: 16.82 seconds.
- Revised combined presence: 271.27 seconds.
- Unknown duration increased from 32.30 to 66.33 seconds.
- Incorrect initial bystander selection was observed.
- Lecturer acquisition occurred at approximately 9.610 seconds.

Use original unrounded artifacts where available.

Reproduce the current implementation's behavior.

Trace:

- Candidate bounding boxes.
- Person confidence.
- Teacher-role confidence.
- Physical track identifiers.
- Candidate competition.
- Motion consistency.
- Role evidence.
- Candidate rejection reasons.
- Confirmation delays.
- Role switching.
- Occlusion handling.
- Presence-state transitions.

Do not invent actual teacher presence durations.

Do not assume that either previous implementation is more accurate solely because it reports more or less presence.

---

# PHASE B — AUTOMATED HYBRID TEACHER DETECTION INTELLIGENCE

## 8. Improve teacher-role inference architecture

Inspect the existing Hybrid G3 implementation and any subsequent improvements.

Maintain separation between:

1. Person detection.
2. Physical tracking.
3. Teacher-role inference.
4. Primary lecturer selection.
5. Temporal presence inference.

A detected person is not automatically a teacher.

A stable tracking ID is not proof of teacher identity.

A high person-detection confidence is not equivalent to high teacher-role confidence.

Evaluate a lightweight multi-signal teacher-role architecture using available evidence.

Potential signals include:

- Existing teacher-role classifier.
- Person-detection confidence.
- Physical track continuity.
- Spatial position.
- Teaching-area occupancy.
- Sustained instructional behavior.
- Movement patterns.
- Pose information.
- Board interaction.
- Standing and sitting transitions.
- Interaction with seated classroom occupants.
- Temporal role consistency.
- Candidate competition.
- Evidence accumulation.
- Evidence decay.
- Classroom-specific contextual priors.

Do not use any single contextual feature as conclusive proof of teacher role.

Do not assume that teachers always stand.

Do not assume that students always sit.

Do not assume that teachers remain near the board.

Handle student presentations, seated lecturers and lecturers moving among students.

---

## 9. Evaluate pretrained models and available datasets

Audit all existing pretrained weights and dataset resources.

Identify additional lightweight models only where they address a demonstrated limitation.

Potential categories:

- Person detection.
- Pose estimation.
- Human activity recognition.
- Classroom activity recognition.
- Teacher-role classification.
- Physical tracking.

Verify:

- Actual model capabilities.
- Model architecture.
- Supported inference devices.
- License.
- Dataset provenance.
- Label definitions.
- Permitted institutional usage.
- Storage requirements.
- Memory requirements.

Do not claim that a generic COCO person detector distinguishes teachers from students.

Do not download unnecessary datasets or heavyweight models.

Prefer existing compatible resources.

If additional resources are unavailable or unsuitable, document the limitation and continue with justified existing capabilities.

---

## 10. Automated pseudo-labeling

Implement or improve automated pseudo-label generation where justified.

Use authorized footage only.

Generate provisional labels using:

- Complementary model agreement.
- Sustained role evidence.
- Track continuity.
- Temporal consistency.
- Confidence margins.
- Competing candidate rejection.
- Reliable negative examples.
- Ambiguity rejection.

Maintain explicit provenance categories:

- Original external dataset labels.
- Existing verified labels.
- Automated pseudo-labels.
- Model-generated candidates.
- Uncertain predictions.
- Human-verified labels, if independently available.

Never convert automated labels into human-verified labels.

Prevent self-training feedback loops.

If training is justified:

- Freeze the existing baseline checkpoint.
- Version the pseudo-label dataset.
- Separate development and evaluation recordings.
- Prevent recording-level and classroom-level leakage.
- Preserve negative examples.
- Reject contradictory labels.
- Record training configuration and model provenance.
- Compare candidate behavior against the frozen baseline.
- Retain rollback capability.

Do not train a new model merely to satisfy this phase.

Only retain training changes supported by measurable evidence.

---

## 11. Improve initial teacher acquisition

Address the known problem where the first visible person or a bystander becomes the primary teacher candidate.

Implement evidence-supported mechanisms for:

- Candidate probation.
- Minimum temporal evidence.
- Competing candidate evaluation.
- Confidence-margin requirements.
- Initial acquisition safeguards.
- Evidence accumulation and decay.
- Controlled primary-role assignment.
- Recovery from incorrect candidate selection.

Do not use recording-specific hardcoded rules.

Do not use specific filenames, timestamps, tracking IDs or camera identifiers as shortcuts for identifying the teacher.

Avoid excessive confirmation delays that artificially reduce presence duration.

Distinguish:

- First observable candidate evidence.
- First justified teacher-role observation.
- Role confirmation time.

Where supported, associate confirmation with the earlier justified observation without inventing an earlier physical arrival.

---

## 12. Improve role persistence and candidate switching

Implement or refine:

- Hysteresis.
- Confidence margins.
- Role evidence decay.
- Motion compatibility.
- Controlled candidate switching.
- Track fragmentation recovery.
- Reacquisition after temporary occlusion.
- Prevention of stale-role inheritance.
- Multiple candidate handling.

A stable tracking identifier must not override contradictory motion or role evidence.

A newly detected student must not inherit the teacher role merely because an old teacher track disappeared.

Avoid both excessive candidate switching and indefinite attachment to an incorrect candidate.

Keep uncertainty explicit when evidence is insufficient.

---

## 13. Automated classroom contextual adaptation

Investigate whether useful classroom context can be derived automatically from repeated observations.

Potential contextual regions:

- Teaching area.
- Seating area.
- Board or presentation area.
- Common movement paths.
- Observable doorway regions.
- Camera blind spots.

Treat automatically generated regions as provisional contextual priors.

Do not require manual region drawing.

Optional administrator correction may be supported but must not block automatic operation.

Do not infer physical classroom exit from a person leaving the camera frame unless sufficient evidence supports that conclusion.

Preserve per-camera configuration and provenance.

---

# PHASE C — TEMPORAL PRESENCE AND DURATION RELIABILITY

## 14. Audit the teacher presence state machine

Use the existing canonical presence engine as the authoritative duration source.

Ensure it can distinguish:

- No justified teacher candidate.
- Teacher candidate under probation.
- Confirmed teacher-role presence.
- Evidence-supported inferred continuity.
- Temporary occlusion.
- Temporary absence.
- Uncertain role.
- Confirmed absence.
- Missing footage.
- Reacquisition.
- Final departure.

Reuse existing states where equivalent functionality exists.

Do not introduce competing temporal engines.

Document the permitted state transitions and evidence requirements.

---

## 15. Correct arrival and departure estimation

Distinguish:

- Physical entry into the classroom.
- First visible observation.
- Teacher-role acquisition.
- Arrival confirmation.
- Last confirmed observation.
- Tracking loss.
- Observable physical departure.
- Departure confirmation.

Use source timestamps rather than processing completion time.

Use directional doorway-crossing evidence only when the doorway is observable and the trajectory supports it.

Where exact entry or exit is not observable, provide estimated event timestamps or uncertainty bounds.

Handle teachers already present when recording begins.

Handle teachers still present when recording ends.

Do not fabricate events outside available footage.

---

## 16. Temporary absence and return

Support multiple absence and return cycles within one lecture.

Distinguish temporary absence from final early departure.

Do not mark a teacher absent immediately after a missed detection.

Do not maintain confirmed presence indefinitely through stale tracks.

Use bounded, evidence-supported continuity inference.

If a teacher returns after an apparent departure:

- Preserve the original departure event.
- Record the return event.
- Calculate the temporary absence duration.
- Correct provisional report status.
- Recalculate final early departure only when sufficient evidence is available.

Handle multiple returns and subsequent departures.

---

## 17. Exact duration reconciliation

Use validated, non-overlapping canonical intervals.

Maintain separate durations for:

- Confirmed presence.
- Inferred presence.
- Confirmed absence.
- Uncertainty.
- Missing footage.

Ensure every scheduled interval reconciles exactly, within documented numerical tolerance.

Never count overlapping intervals twice.

Never calculate authoritative presence solely as:

`last_seen - first_seen`

Never count stale retained tracks as current confirmed detections.

Never inflate presence duration using grace periods.

Ensure Studio, live monitoring, scheduled monitoring, reports and exports consume the same canonical values.

Handle variable frame rates, dropped frames, recording offsets, camera outages and timestamp discontinuities.

---

## 18. Presence confidence and uncertainty

Do not collapse uncertainty into absence.

Do not treat missing footage as teacher absence.

Provide an explicit confidence or evidence-quality summary based on documented evidence.

Where appropriate, expose:

- Observation coverage.
- Confirmed presence duration.
- Inferred presence duration.
- Confirmed absence duration.
- Unknown duration.
- Missing footage duration.
- Teacher-role confidence summary.
- Candidate ambiguity.
- Entry and exit uncertainty bounds.

Do not present confidence as measured accuracy.

Ensure ambiguous or insufficient evidence produces a review-required or uncertain result rather than an unsupported disciplinary conclusion.

---

# PHASE D — AUTOMATED TIMETABLE AND CLASSROOM MONITORING

## 19. Verify timetable architecture

Inspect the existing timetable PDF, CSV and XLSX import implementation.

Preserve the college timetable structure:

- P1: 09:00–09:55.
- P2: 09:55–10:50.
- P3: 10:50–11:45.
- P4: 11:45–12:40.
- P5: 12:40–13:35.
- P6: 13:35–14:30.
- P7: 14:30–15:25.
- P8: 15:25–16:20.

Support:

- 55-minute lectures.
- 110-minute practical sessions.
- Parallel student groups.
- Different classrooms.
- Different teachers.
- Different subjects.
- Unallocated periods.
- Schedule versions.
- Effective dates.
- Holidays.
- Cancelled lectures.
- Substitute lecturers where administratively configured.

Use the actual institutional timetable as authoritative.

Use the configured institutional timezone, currently expected to be Asia/Kolkata.

Do not use the development machine's local timezone as the authoritative timetable timezone.

---

## 20. Automatic schedule-to-camera association

Verify or implement reliable associations between:

- Classroom.
- Camera.
- Timetable entry.
- Monitoring session.
- Scheduled teacher.
- Subject.
- Period.
- Student group.
- Schedule version.

Prevent accidental association of parallel practical groups with the wrong camera.

Prevent one classroom's observations from being attributed to another classroom.

Handle missing or inactive camera assignments explicitly.

Do not infer named teacher identity from the schedule alone.

---

## 21. Automatic scheduled monitoring

Inspect the existing scheduler and background monitoring services.

Where missing or incomplete, implement automatic monitoring based on active timetable entries.

Required workflow:

1. Resolve upcoming lecture.
2. Resolve assigned classroom and camera.
3. Validate camera availability.
4. Start or associate the monitoring session.
5. Observe the configured arrival window.
6. Continue monitoring throughout the scheduled period.
7. Evaluate temporary absence and return.
8. Evaluate early departure.
9. Finalize canonical presence.
10. Generate applicable reports.
11. Persist session summary.
12. Release resources appropriately.

Prevent duplicate monitoring sessions.

Ensure schedule changes are handled safely.

Support restart recovery.

Handle missed scheduler ticks.

Use idempotent job identifiers.

Do not introduce an unnecessary external scheduling service if the existing architecture is sufficient.

---

## 22. Consecutive lecture transitions

Handle adjacent lectures in the same classroom.

Example:

- Period 1 ends at 09:55.
- Period 2 begins at 09:55.

Do not automatically carry the previous lecturer's role assignment into the next lecture.

Distinguish:

- Same scheduled teacher continuing.
- Different scheduled teacher.
- Previous lecturer still present.
- Incoming lecturer.
- Ambiguous lecturer transition.

Preserve physical track continuity where useful, but reevaluate teacher-role and schedule association.

Do not claim named identity without independent evidence.

Ensure each lecture receives its own canonical duration and report lifecycle.

---

## 23. Live RTSP monitoring reliability

Audit live monitoring for:

- RTSP connection failures.
- Authentication failures.
- Stream interruptions.
- Camera restarts.
- Decoder failures.
- Frame timestamp discontinuities.
- Reconnection.
- Backpressure.
- Queue growth.
- Memory growth.
- Worker shutdown.
- Server restart.
- Duplicate sessions.

Implement bounded reconnection behavior.

Expose clear camera states:

- Online.
- Connecting.
- Monitoring.
- Reconnecting.
- Offline.
- Degraded.
- Error.

Missing stream intervals must become missing-footage intervals, not confirmed absence.

Preserve previously accumulated valid presence data after reconnection.

---

## 24. Recorded video monitoring

Verify Studio and uploaded video workflows.

Ensure recorded analysis supports:

- Correct video duration.
- Source timestamps.
- Variable frame rates.
- Supported video codecs.
- Rotation metadata.
- Different aspect ratios.
- Progress reporting.
- Cancellation.
- Retry.
- Failed-job recovery.
- Annotated video playback.
- Bounding-box alignment.
- Annotated MP4 export.
- Schedule association.
- Canonical report generation.

Keep analysis progress separate from playback time.

Prevent incomplete processing from being presented as completed analysis.

Do not allow report generation to silently treat unprocessed video sections as absence.

---

# PHASE E — AUTOMATIC EXCEPTION REPORT GENERATION

## 25. Preserve existing report designs

The current report implementation includes:

- `canonical_reports.py`.
- `exception_reports.py`.
- `api/reports.py`.
- `reports_cards.css`.
- `reports_cards.js`.
- `reports.html`.
- `reports.js`.

Inspect the actual current paths.

Preserve the integrated Urbanist visual design.

Do not rebuild the reports page unnecessarily.

Maintain:

- Responsive report cards.
- Key-figure tiles.
- Canonical timelines.
- Class details.
- Evidence grids.
- Policy explanations.
- Secure exports.
- In-page report viewing.

---

## 26. Verify automatic Class Start Report triggers

The existing evaluator supports:

- ON_TIME.
- LATE_START.
- VERY_LATE_ARRIVAL.
- NOT_ATTENDED_WITHIN_WINDOW.
- UNCERTAIN.
- INSUFFICIENT_FOOTAGE.
- PENDING.

Verify that these statuses are generated automatically from actual recorded and live monitoring workflows.

The reported current policy is:

- Arrival grace: 300 seconds.
- Arrival window: 900 seconds.
- Arrival confirmation: 10 seconds.

Use the actual configured policy rather than hardcoded frontend values.

Verify exact boundary semantics.

Do not generate non-attendance merely because the detector failed to select a teacher.

Distinguish confirmed absence from insufficient evidence.

Ensure late arrival after the initial monitoring window is handled through a consistent report update or supersession mechanism.

---

## 27. Verify automatic Early End Report triggers

The existing evaluator supports:

- ENDED_ON_TIME.
- RETURNED_BEFORE_END.
- PROVISIONAL_EARLY_DEPARTURE.
- ENDED_EARLY_DID_NOT_RETURN.
- INCOMPLETE_MONITORING.
- UNCERTAIN.

Verify that actual monitoring sessions invoke this logic automatically.

The supplied report design uses:

- Early-end cutoff: 300 seconds before scheduled end.
- Departure confirmation: 120 seconds.

Confirm the authoritative configured values.

Do not finalize DID_NOT_RETURN before the relevant monitoring window closes.

Support multiple departure and return events.

Correctly distinguish temporary absence from final early departure.

Do not generate final early departure when monitoring ended prematurely or footage is insufficient.

---

## 28. Report lifecycle and idempotency

Verify:

- PENDING.
- PROVISIONAL.
- FINALIZED.
- SUPERSEDED.
- Correction history where supported.

Ensure:

- No duplicate reports after repeated scheduler ticks.
- No duplicate reports after server restart.
- No duplicate reports after camera reconnection.
- No future events relative to report generation time.
- No contradictory finalized outcomes for the same event version.
- Policy snapshots remain immutable for historical reports.
- Model and configuration provenance is preserved.
- Report corrections remain auditable.

Use database uniqueness constraints and transactional behavior where appropriate.

Do not rely solely on frontend duplicate prevention.

---

## 29. Evidence capture and integrity

Verify real evidence capture throughout the complete monitoring pipeline.

Capture relevant evidence around:

- Scheduled start.
- Grace-period expiry.
- Observable arrival.
- Arrival confirmation.
- Arrival-window expiry.
- Last confirmed presence.
- Observable departure.
- Departure confirmation.
- Temporary absence.
- Return.
- Scheduled end.

Preserve:

- Camera ID.
- Session ID.
- Source timestamp.
- Evidence provenance.
- Actual bounding-box coordinates.
- Person confidence.
- Teacher-role confidence.
- Relevant tracking ID.
- Presence state.

Do not fabricate evidence frames.

Do not use sample placeholders as production evidence.

Do not expose private filesystem paths.

Ensure evidence belongs to the correct report and session.

Preserve required evidence under storage-retention policies.

---

## 30. Report API and export security

The previous implementation restricts evidence URLs to same-origin `/api/` or `/static/` paths.

This is not sufficient by itself.

Audit:

- Evidence endpoint authorization.
- Report object-level authorization.
- Cross-session evidence access.
- Direct static-file access.
- Path traversal.
- Encoded traversal.
- URL normalization.
- Redirect behavior.
- Unauthorized downloads.
- Malicious report identifiers.
- Invalid export formats.
- Missing evidence.
- CSV formula injection.
- PDF rendering resource access.
- External resource fetching.
- Sensitive data leakage.

Private classroom evidence must not be publicly accessible merely because its URL begins with `/static/`.

Use protected evidence-serving endpoints where required.

Verify PDF, CSV and JSON exports contain consistent authoritative values.

Do not introduce unsafe remote resource fetching during PDF generation.

---

# PHASE F — OPERATIONAL DASHBOARD AND ADMINISTRATION

## 31. Improve operational dashboard

Inspect the existing dashboard before modifying it.

Provide meaningful operational information using actual backend data.

Where appropriate, display:

- Active classrooms.
- Online cameras.
- Offline cameras.
- Active lectures.
- Upcoming lectures.
- Completed lectures.
- Current monitoring sessions.
- Teacher-role presence status.
- Late arrival events.
- Provisional early departure events.
- Finalized early departure events.
- Uncertain monitoring results.
- System resource utilization.
- Storage usage.
- Recent reports.

Do not display fabricated analytics.

Do not calculate teacher attendance statistics from uncertain observations without appropriate qualification.

Preserve existing visual design and Urbanist typography.

---

## 32. Monitoring policy administration

Inspect existing settings and configuration mechanisms.

Where missing, provide secured administrative controls for supported policy values.

Potential settings:

- Arrival grace period.
- Arrival monitoring window.
- Arrival confirmation duration.
- Early-end cutoff.
- Departure confirmation duration.
- Minimum observation coverage.
- Maximum inferred continuity.
- Camera reconnection settings.
- Report generation behavior.
- Evidence retention.
- Monitoring retention.

Use validated ranges.

Reject contradictory settings.

Do not expose arbitrary internal model thresholds without appropriate safeguards and explanation.

Persist configuration changes securely.

Record who changed a policy and when.

Apply policy snapshots to monitoring sessions and reports.

Do not silently rewrite historical reports when policies change.

---

## 33. In-application notifications

Inspect the existing notification system.

Where incomplete, provide consistent in-application notifications for:

- Late arrival.
- Arrival-window expiry.
- Suspected early departure.
- Teacher return.
- Final early departure.
- Camera disconnection.
- Camera reconnection.
- Failed monitoring jobs.
- Storage warnings.
- Report generation failures.

Distinguish provisional events from finalized events.

Avoid duplicate notifications.

Do not use browser alert dialogs.

Use existing toast, banner or notification-center conventions.

Do not send external emails or messages unless an existing authorized integration is configured.

---

## 34. Storage and retention automation

Preserve the existing secure Data and Storage Management implementation.

Verify:

- Database size statistics.
- Filesystem size statistics.
- Retention dry-run.
- Selective cleanup.
- Backup generation.
- Backup checksum.
- Isolated restore verification.
- Reset safeguards.
- Recent authentication.
- Super-admin authorization.
- Maintenance locking.

Where appropriate, implement configurable automatic retention using the existing scheduling architecture.

Automatic cleanup must:

- Exclude active sessions.
- Preserve required report evidence.
- Preserve security audit logs.
- Preserve protected configuration.
- Preserve required benchmark artifacts.
- Respect institutional retention policies.
- Record cleanup outcomes.
- Be idempotent.
- Fail safely.

Do not execute a real destructive reset against the user's database.

Do not delete private recordings merely to free storage.

---

# PHASE G — SECURITY, PERFORMANCE AND RELIABILITY

## 35. Authentication and authorization audit

Preserve the existing login-only administrative system.

Do not add public signup.

Inspect:

- Password hashing.
- Session security.
- Cookie flags.
- CSRF protection.
- Session expiry.
- Logout.
- Session invalidation.
- Brute-force protection.
- Login rate limiting.
- Account provisioning.
- Admin and super-admin permissions.
- Recent-authentication requirements.
- Audit logging.
- Secure bootstrap.
- Secret management.

Ensure production does not rely on development-only HTTP cookie settings.

Prevent unauthorized access to:

- Camera streams.
- Uploaded videos.
- Private evidence.
- Reports.
- Exports.
- Timetable administration.
- Policy settings.
- Database management.
- Backups.
- Retention controls.

Do not claim complete security solely because endpoints return 401 without authentication.

Test authenticated users with insufficient privileges as well.

---

## 36. Upload and media security

Audit:

- File extension validation.
- MIME validation.
- Actual media decoding.
- Maximum upload size.
- Filename sanitization.
- Path traversal.
- Temporary-file handling.
- Disk-reserve checks.
- FFmpeg invocation.
- Malformed video handling.
- Unsupported codecs.
- Upload interruption.
- Concurrent uploads.
- Cleanup after failed processing.

Do not use shell interpolation with untrusted filenames.

Ensure failed uploads do not leave large orphaned files.

Preserve correct 4xx and 5xx response semantics.

Do not weaken upload safeguards to make tests pass.

---

## 37. Camera and network security

Inspect camera configuration and RTSP connection handling.

Protect camera credentials.

Do not expose credentials in:

- Frontend responses.
- Logs.
- Reports.
- Exceptions.
- Export files.
- Git history.

Validate administrator-provided camera URLs.

Prevent unauthorized network access through arbitrary camera or media URLs.

Allow legitimate institutional camera networks through explicitly configured controls.

Do not implement blanket restrictions that break authorized private-network RTSP cameras.

---

## 38. Performance profiling

Measure actual performance on the MacBook M2.

Record:

- Person detection throughput.
- Teacher-role inference throughput.
- End-to-end processing FPS.
- Real-time processing ratio.
- CPU utilization.
- MPS utilization where available.
- Peak memory usage.
- Queue sizes.
- Database write rates.
- Disk growth.
- Report generation latency.
- Evidence capture overhead.
- Camera reconnection latency.

Profile the current baseline before optimization.

Optimize demonstrated bottlenecks.

Potential improvements:

- Bounded frame queues.
- Efficient decoding.
- Selective secondary inference.
- Lightweight feature extraction.
- Batch database writes where appropriate.
- Reduced redundant image encoding.
- Reuse of evidence files.
- Appropriate inference resolution.
- Adaptive workload scheduling.

Do not silently sacrifice temporal accuracy through undocumented frame skipping.

Document every sampling decision.

---

## 39. Multi-camera capacity assessment

Do not assume the MacBook can monitor an unlimited number of classrooms.

Measure supported concurrency incrementally.

Where feasible, test:

- One camera.
- Two cameras.
- Additional cameras only when resources permit.

Record:

- Per-camera processing rate.
- Aggregate throughput.
- Memory pressure.
- Frame backlog.
- Processing latency.
- Dropped-frame behavior.
- Resource exhaustion.

Implement safe concurrency limits and backpressure.

Do not claim a production camera capacity that has not been measured.

Provide hardware scaling recommendations based on actual observed performance.

---

## 40. Long-running reliability testing

Perform practical sustained monitoring tests.

Use authorized footage or controlled RTSP fixtures.

Where feasible, include:

- Continuous monitoring.
- Stream disconnection and reconnection.
- Multiple consecutive lecture windows.
- Temporary teacher absence.
- Scheduler restart.
- Application restart.
- Database interruption.
- Low-storage conditions.
- Failed evidence generation.
- Concurrent report generation.

Use accelerated synthetic time where appropriate for policy-boundary tests.

Clearly distinguish accelerated tests from actual wall-clock endurance tests.

Measure memory and storage growth.

Investigate leaks and resource accumulation.

Do not claim a 24-hour endurance test unless it actually ran for that duration.

---

# PHASE H — EVALUATION, ACCEPTANCE AND DEPLOYMENT

## 41. Automated evaluation without manual annotation

The user will not manually annotate footage.

Continue using:

- Existing 35-recording benchmark.
- Authorized college CCTV recordings.
- Existing legitimately labeled external datasets.
- Synthetic controlled sequences.
- Automated consistency diagnostics.
- Frozen baseline comparisons.

Evaluate:

- Tracking fragmentation.
- Candidate switching frequency.
- Role-confidence stability.
- Initial candidate acquisition behavior.
- Stale-track accounting.
- Reacquisition behavior.
- Temporal interval consistency.
- Duration reconciliation.
- Unknown coverage.
- Missing-footage coverage.
- Processing throughput.
- Memory consumption.

Where independently labeled external data supports a metric, report the exact applicable metric and dataset.

Do not present:

- Pseudo-label agreement as accuracy.
- Synthetic accuracy as college CCTV accuracy.
- Lower uncertainty as proof of correctness.
- Higher presence duration as proof of correctness.
- Fewer candidate switches as proof of correct teacher selection.

Preserve the existing temporal evaluator for optional future independent reference data.

---

## 42. Baseline and candidate comparison

Freeze a reproducible baseline using the actual current model and configuration.

For every meaningful detection improvement, compare:

- Model version.
- Configuration version.
- Source recording.
- Processing conditions.
- Teacher candidate behavior.
- Tracking behavior.
- Presence intervals.
- Confirmed duration.
- Inferred duration.
- Unknown duration.
- Missing footage.
- Resource consumption.

Include Day25 and Mar31.

Use identical source recordings and comparable settings.

Document why each candidate change is retained or rejected.

Do not select a model based solely on increased confidence.

Retain rollback capability.

---

## 43. Mandatory end-to-end acceptance scenarios

Create or extend controlled fixtures for the following cases.

### Arrival

- Teacher present before scheduled start.
- Teacher arrives at scheduled start.
- Teacher arrives within grace.
- Teacher arrives exactly at grace boundary.
- Teacher arrives after grace.
- Teacher arrives at arrival-window boundary.
- Teacher arrives after arrival window.
- No justified teacher presence.
- Insufficient footage.
- Ambiguous teacher role.

### Presence

- Continuous presence.
- Seated lecturer.
- Lecturer moving among students.
- Student presentation.
- Multiple teacher candidates.
- Temporary occlusion.
- Tracking fragmentation.
- Incorrect initial candidate.
- Reacquisition.

### Departure

- Teacher remains until scheduled end.
- Departure within allowed end grace.
- Early departure without return.
- Temporary departure and return.
- Multiple departures and returns.
- Return followed by final early departure.
- Camera failure during departure.
- Recording ends before scheduled end.

### Scheduling

- 55-minute lecture.
- 110-minute practical.
- Parallel student groups.
- Consecutive lectures.
- Cancelled lecture.
- Missing camera assignment.
- Schedule update.
- Application restart.

### Reporting

- Automatic Class Start Report generation.
- Automatic Early End Report generation.
- Provisional report update.
- Finalization.
- Supersession.
- Duplicate prevention.
- Evidence capture.
- PDF export.
- CSV export.
- JSON export.

### Security

- Unauthenticated access.
- Insufficient privilege.
- Unauthorized report access.
- Unauthorized evidence access.
- Unauthorized export access.
- Path traversal.
- Malicious payloads.
- CSV formula injection.
- Unauthorized reset.
- Unauthorized backup access.

Verify complete workflows, not only isolated helper functions.

---

## 44. Browser and frontend verification

Use Playwright or available browser tooling.

Open the actual running application.

Test relevant existing views, including:

- Login.
- Dashboard.
- Live monitoring.
- Studio.
- Camera management.
- Classroom management.
- Timetable.
- Reports.
- Administrative settings.
- Data and Storage Management.

Test at:

- 1440 × 900.
- 1280 × 800.
- 768 × 1024.
- 390 × 844.

Verify:

- Correct Urbanist font loading.
- Responsive layouts.
- No unintended horizontal overflow.
- Accessible controls.
- Loading states.
- Empty states.
- Error states.
- Camera status updates.
- Report lifecycle updates.
- Evidence image rendering.
- Canonical timeline rendering.
- Export functionality.
- Authentication redirects.
- No unexpected JavaScript errors.
- No unexpected HTTP 5xx responses.

Inspect actual screenshots.

Do not claim browser verification based solely on HTTP requests.

---

## 45. Code quality and regression testing

Run the relevant targeted tests after each implementation phase.

At final verification, run:

- Full pytest regression suite.
- MediaMTX and FFmpeg RTSP integration.
- PostgreSQL integration.
- Canonical presence tests.
- Canonical report tests.
- Scheduler tests.
- Authentication tests.
- Authorization tests.
- Upload security tests.
- Evidence security tests.
- Export tests.
- Retention tests.
- Backup and restore tests.
- JavaScript syntax checks for each relevant file.
- Python compileall.
- Existing linting and static-analysis tools.

Do not compare incompatible static-analysis configurations as if their diagnostic counts were directly comparable.

Do not suppress diagnostics indiscriminately.

Do not remove tests merely to obtain a passing suite.

Preserve production safeguards.

---

## 46. Deployment readiness

Inspect the existing deployment configuration.

Prepare or improve documented deployment instructions covering:

- Environment setup.
- Dependency installation.
- PostgreSQL setup.
- Database migrations.
- Secure admin provisioning.
- Secret configuration.
- Model availability.
- Camera configuration.
- Institutional timezone.
- Timetable import.
- Application startup.
- Background monitoring.
- Reverse proxy and HTTPS where applicable.
- Logging.
- Health checks.
- Backup.
- Restore.
- Retention.
- Restart recovery.
- Upgrade and rollback.

Reuse existing deployment tooling.

Do not introduce Kubernetes or other unnecessary infrastructure for the current development scale.

Do not expose the development server publicly without appropriate security configuration.

---

## 47. Documentation and progress tracking

Maintain:

`docs/IMPLEMENTATION_PROGRESS.md`

For every phase, record:

- Phase name.
- Starting commit.
- Objective.
- Existing implementation findings.
- Files modified.
- Root causes corrected.
- Architectural decisions.
- Model decisions.
- Dataset provenance.
- Configuration changes.
- Tests executed.
- Test results.
- Browser verification.
- Performance measurements.
- Remaining limitations.
- Local commit hash.
- Exact resume point.

Create or update concise documentation where necessary:

- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/MODEL_AND_INFERENCE_GUIDE.md`
- `docs/MONITORING_OPERATIONS_GUIDE.md`
- `docs/SECURITY_REVIEW.md`
- `docs/PERFORMANCE_BENCHMARK.md`
- `docs/DEPLOYMENT_GUIDE.md`
- `docs/FINAL_ACCEPTANCE_REPORT.md`

Reuse equivalent existing documents rather than creating duplicates.

---

## 48. Git checkpoints and interruption recovery

Create coherent local commits after verified implementation phases.

Do not push to origin without explicit authorization.

Do not commit:

- Private CCTV footage.
- Private evidence images.
- Database backups.
- Credentials.
- Secrets.
- Large generated artifacts.
- Unauthorized datasets.

Before a long-running task, record the exact intended operation and expected output.

If interrupted by context limits, usage limits or environment failure:

- Preserve completed work.
- Record the exact current phase.
- Record uncommitted changes.
- Record running or interrupted tasks.
- Record the last passing test result.
- Record the exact next command.
- Record remaining work.

Ensure another Codex session can resume without repeating completed phases.

---

## 49. Implementation execution rules

Execute phases sequentially unless independent tasks can safely run in parallel.

Do not stop after producing an audit.

Do not stop after writing documentation.

Do not stop solely because human annotation is unavailable.

Do not ask the user to approve routine implementation decisions.

Only request user input for genuine blockers involving:

- Missing credentials.
- Missing authorized camera access.
- Destructive operations.
- Institutional authorization.
- Irreversible external actions.
- Unavailable required hardware.
- Essential requirements that cannot be safely inferred.

Continue all independent work while documenting genuine blockers.

Do not make unnecessary changes to verified modules.

Prioritize actual detection, monitoring and reporting reliability over adding cosmetic features.

---

## 50. Final completion report

At the end, provide a detailed implementation report containing:

### Repository

- Starting commit.
- Final local commit.
- Branch.
- Working-tree status.

### Implementation

- Completed phases.
- Modified files.
- Actual defects corrected.
- New functionality.
- Existing functionality reused.

### Detection intelligence

- Model changes.
- Teacher-role inference changes.
- Tracking changes.
- Temporal changes.
- Pseudo-labeling changes, if any.
- Day25 and Mar31 comparisons.
- Remaining accuracy limitations.

### Monitoring

- Scheduled monitoring behavior.
- Camera reconnection behavior.
- Consecutive lecture handling.
- Recorded video behavior.
- Restart recovery.

### Reporting

- Automatic report triggers.
- Report lifecycle.
- Evidence integrity.
- Export verification.

### Security

- Authentication findings.
- Authorization findings.
- Evidence access controls.
- Upload security.
- Remaining security risks.

### Performance

- Measured processing throughput.
- Peak memory usage.
- Storage consumption.
- Tested camera concurrency.
- Actual endurance-test duration.

### Verification

- Total tests passed.
- Total subtests passed.
- Failed tests.
- Static-analysis results.
- Browser verification results.
- Integration-test results.

### Deployment

- Startup instructions.
- Required configuration.
- Remaining external dependencies.
- Operational limitations.

Do not describe ClassPulse as production-ready unless the defined acceptance criteria are actually satisfied.

Explicitly state that real-world teacher-role accuracy remains unverified if independent reference data is unavailable.

Begin actual repository inspection and implementation now, starting with Phase A and continuing through all technically justified phases.
---

# Stabilization and institutional pilot brief

# CLASSPULSE — FINAL STABILIZATION, CODE QUALITY, PERFORMANCE ENGINEERING, SECURITY AND INSTITUTIONAL PILOT READINESS

## 1. Objective

Continue actual implementation and verification of the existing ClassPulse Teacher Presence and Monitoring System.

Latest reported commits:

- `35203b1`
- `9b38daa`

Branch: `main`

Repository:

`/Users/datalynx/Downloads/classpulse_starter`

The working tree was reported clean.

The previous readiness implementation has been completed. Do not repeat completed development unnecessarily.

This phase must concentrate on:

1. Resolving existing code-quality diagnostics.
2. Improving justified teacher-role detection weaknesses.
3. Establishing reproducible inference benchmarks.
4. Measuring simultaneous-camera capacity.
5. Conducting sustained monitoring tests.
6. Verifying failure recovery.
7. Hardening production security.
8. Preparing institutional pilot deployment.
9. Completing operational documentation.
10. Establishing a defensible release candidate.

Do not rebuild the project.

Do not introduce unrelated features or redesign verified frontend pages.

---

## 2. Recover repository context

Before modifying any files, inspect:

- Git status and current HEAD.
- Commits `35203b1` and `9b38daa`.
- `docs/FINAL_IMPLEMENTATION_PLAN.md`.
- `docs/FINAL_ACCEPTANCE_REPORT.md`.
- `docs/IMPLEMENTATION_PROGRESS.md`.
- Existing architecture documentation.
- Existing code-quality reports.
- Existing performance benchmarks.
- Model and dataset manifests.
- Deployment configuration.
- Database schema and migrations.
- Existing tests and fixtures.
- Current environment configuration.
- Running application processes.
- Available storage and memory.

Recover the exact resume point from the existing documentation.

Identify which requirements in this prompt are already implemented and verified.

Reuse existing functionality and avoid duplicate modules.

Do not revert unrelated changes.

---

## 3. Mandatory user constraints

The user will not perform manual annotation.

Therefore:

- Do not require bounding-box annotation.
- Do not require temporal interval annotation.
- Do not block implementation because human-reviewed labels are unavailable.
- Preserve optional annotation and evaluation tooling.
- Use legitimate pretrained models and independently labeled external datasets where applicable.
- Use automated pseudo-labeling only where technically justified.
- Never fabricate ground truth.
- Never mark automated labels as human-verified.
- Never claim independently verified college CCTV accuracy without independent reference data.

Do not introduce facial recognition or biometric identity verification.

The scheduled teacher's name must not be presented as the verified identity of a detected person.

The system must preserve uncertainty rather than manufacture a definitive attendance result.

---

## 4. Preserve verified baseline

Latest reported verification:

- 277 pytest tests passed.
- 10 subtests passed.
- Zero failed tests.
- MediaMTX and FFmpeg RTSP integration passed.
- Chrome verification passed at four viewport sizes.
- Python compilation passed.
- JavaScript syntax checks passed.
- Git diff checks passed.
- Pyright reported 108 existing diagnostics.

Latest reported behavior:

- Mar31 initial foreground candidate was withheld.
- Later candidate acquired at 4.404 seconds.
- Previous baseline acquisition was 10.410 seconds.
- Day25 presence intervals matched baseline exactly.
- A 65.86-second MPS interruption test successfully reconnected.
- Observations were preserved before and after interruption.
- The resulting report contained 9.99 seconds of No Data.
- Canonical reporting and retention integration were completed.

Preserve these verified behaviors unless a demonstrated defect requires correction.

---

# PHASE 1 — CODE QUALITY AND STATIC ANALYSIS

## 5. Investigate all 108 Pyright diagnostics

Run the exact existing Pyright configuration used for the reported baseline.

Record:

- Pyright version.
- Python interpreter.
- Configuration file.
- Included and excluded paths.
- Diagnostic rules.
- Total diagnostics.
- Diagnostics grouped by file.
- Diagnostics grouped by rule.
- Diagnostics grouped by severity.

Do not compare strict-mode results with workspace-mode results as if they are equivalent.

Classify every diagnostic into:

1. Genuine runtime defect.
2. Incorrect type annotation.
3. Optional or nullable value handling.
4. Incorrect third-party typing.
5. Missing dependency or stub.
6. Test fixture typing issue.
7. Framework-specific false positive.
8. Configuration issue.
9. Other documented category.

Prioritize genuine runtime defects.

---

## 6. Correct genuine diagnostics

Resolve issues involving:

- Optional values.
- Nullable database fields.
- Incorrect dictionary and list assumptions.
- Invalid return types.
- Incompatible function signatures.
- Incorrect model attributes.
- Missing imports.
- Unreachable code.
- Invalid state transitions.
- Incorrect async handling.
- Database query typing.
- API payload typing.
- NumPy and OpenCV typing where practical.
- PyTorch inference types.
- SQLAlchemy or existing ORM typing.
- FastAPI dependency typing.
- Test fixture typing.

Use precise type annotations.

Do not indiscriminately introduce `Any`.

Do not disable Pyright rules merely to reduce the diagnostic count.

Do not introduce broad `type: ignore` comments.

Where a third-party false positive genuinely requires a narrow suppression, document the reason.

Target zero genuine actionable diagnostics.

If zero total diagnostics is impractical because of verified third-party limitations, report the exact residual diagnostics and justification.

Run focused tests after each coherent correction.

---

## 7. Audit JavaScript and frontend quality

Run syntax checks individually for every relevant JavaScript file.

Inspect for:

- Undefined variables.
- Unhandled promise rejections.
- Incorrect API response assumptions.
- Null DOM references.
- Duplicate event listeners.
- Unbounded polling.
- Unreleased timers.
- Memory leaks.
- Unsafe HTML interpolation.
- Invalid date handling.
- Stale monitoring state.
- Incorrect loading indicators.
- Error-handling inconsistencies.

Preserve the existing Urbanist design system.

Do not redesign the frontend unless required to fix a demonstrated defect.

---

# PHASE 2 — DETECTION BASELINE AND INTELLIGENCE VALIDATION

## 8. Freeze reproducible model baseline

Create a reproducible baseline using the current model and configuration.

Record:

- Model architecture.
- Weight file identifiers.
- Weight checksums.
- Model version.
- Person-detection settings.
- Teacher-role inference settings.
- Tracking configuration.
- Temporal configuration.
- Inference resolution.
- Frame-sampling configuration.
- Inference device.
- Relevant dependency versions.
- Git commit.
- Dataset provenance.

Ensure future candidate implementations can be compared against this exact baseline.

Do not duplicate large model weights unnecessarily.

---

## 9. Reproduce Day25 and Mar31

Run the latest implementation against the existing authorized college CCTV recordings.

Compare with historical artifacts.

For Mar31, verify:

- Initial foreground candidate handling.
- Candidate probation.
- Candidate rejection reasons.
- First justified role evidence.
- Teacher-role confirmation.
- Acquisition latency.
- Candidate switching.
- Presence intervals.
- Uncertainty intervals.

For Day25, verify:

- Physical track continuity.
- Teacher-role persistence.
- Presence interval consistency.
- Stale-track handling.
- Uncertainty coverage.
- Duration reconciliation.

Investigate differences from historical results.

Do not assume that the later Mar31 candidate is the correct lecturer solely because acquisition is faster.

Do not claim that unchanged Day25 intervals establish accuracy.

---

## 10. Evaluate additional detection improvements selectively

Inspect existing Hybrid G3 and subsequent role-selection logic.

Investigate demonstrated weaknesses involving:

- Student presentations.
- Seated lecturers.
- Teachers moving among students.
- Foreground bystanders.
- Multiple standing individuals.
- Occlusion.
- Small or distant teachers.
- Partial visibility.
- Lighting changes.
- Camera-angle variation.
- Tracking fragmentation.
- Role switching.
- Consecutive lecturer transitions.

Consider lightweight complementary models or contextual signals only when evidence supports their usefulness.

Potential signals:

- Existing teacher-role classifier.
- Pose estimation.
- Motion consistency.
- Sustained instructional behavior.
- Classroom spatial context.
- Candidate competition.
- Temporal role evidence.

Do not add unnecessary models.

Do not use a single spatial or behavioral feature as proof of teacher role.

Do not train a model solely to satisfy this phase.

Do not optimize toward an invented target presence duration.

---

## 11. Automated dataset and pseudo-label audit

Inspect existing external datasets, annotations and pseudo-labels.

Verify:

- Label provenance.
- Dataset license.
- Actual class definitions.
- Model compatibility.
- Recording-level separation.
- Classroom-level separation.
- Duplicate recordings.
- Data leakage.
- Automated-label confidence.
- Negative examples.
- Ambiguous examples.

If automated pseudo-labeling is useful, retain explicit provenance and uncertainty.

Never train and evaluate against the same generated labels as if they were independent ground truth.

Do not download large datasets without a demonstrated requirement and adequate storage.

Preserve existing verified labels.

---

## 12. Run reproducible benchmark comparisons

Use the existing 35-recording benchmark where authorized and available.

Compare:

- Latest frozen baseline.
- Historical baseline where reproducible.
- Any justified candidate implementation.

Record per recording:

- Source duration.
- Processed duration.
- Person detections.
- Teacher-role observations.
- Physical tracking fragmentation.
- Candidate switches.
- Confirmed presence.
- Inferred presence.
- Confirmed absence.
- Unknown duration.
- Missing-footage duration.
- Processing throughput.
- Peak memory.
- Model and configuration identifiers.

Use identical recordings and comparable conditions.

Clearly distinguish consistency metrics from accuracy metrics.

Retain candidate changes only when supported by reproducible evidence.

---

# PHASE 3 — APPLE M2 PERFORMANCE ENGINEERING

## 13. Establish hardware baseline

Development hardware:

- Apple MacBook M2.
- 8 GB unified memory.
- 256 GB storage.
- macOS.

Inspect actual:

- CPU architecture.
- Available memory.
- Memory pressure.
- Swap usage.
- Free storage.
- PyTorch version.
- MPS availability.
- OpenCV configuration.
- FFmpeg configuration.
- Supported hardware decoding.

Do not assume CUDA availability.

Do not introduce CUDA-specific dependencies.

Record actual environment capabilities.

---

## 14. Profile the complete inference pipeline

Measure time spent in:

1. Video decoding.
2. Frame preprocessing.
3. Person detection.
4. Physical tracking.
5. Teacher-role inference.
6. Optional secondary inference.
7. Temporal-state processing.
8. Database persistence.
9. Evidence capture.
10. Overlay rendering.
11. Report generation.
12. API serialization.

Record:

- Mean latency.
- Median latency.
- P95 latency where sample size permits.
- Processing FPS.
- Effective observation rate.
- Peak memory.
- Queue depth.
- Database write rate.
- Disk growth.

Distinguish model-only inference FPS from complete end-to-end processing FPS.

Optimize demonstrated bottlenecks rather than relying on theoretical improvements.

---

## 15. Compare CPU and MPS

Where supported, benchmark equivalent workloads using:

- CPU.
- Apple MPS.

Use identical recordings, model weights and inference settings.

Compare:

- Processing throughput.
- Latency.
- Peak memory.
- Stability.
- Model-output differences.
- Tracking differences.
- Presence interval differences.
- Unsupported operations.
- Fallback behavior.

Do not select MPS solely because it is available.

Select the most reliable configuration supported by actual measurements.

Preserve a documented CPU fallback.

---

## 16. Optimize bounded workloads

Investigate improvements such as:

- Bounded frame queues.
- Efficient frame decoding.
- Reduced redundant frame copies.
- Selective secondary inference.
- Efficient image encoding.
- Batched database writes.
- Reused model instances where safe.
- Controlled worker concurrency.
- Reduced redundant evidence capture.
- Appropriate inference resolution.
- Bounded caches.

Do not silently introduce frame skipping that compromises temporal behavior.

If sampling changes are necessary:

- Document effective sampling rate.
- Preserve source timestamps.
- Record dropped-frame behavior.
- Evaluate temporal consequences.
- Preserve uncertainty and missing-footage semantics.

---

# PHASE 4 — SIMULTANEOUS CAMERA CAPACITY

## 17. Establish controlled multi-camera fixtures

Use existing MediaMTX and FFmpeg infrastructure.

Create independent controlled RTSP streams using authorized recordings or synthetic fixtures.

Use distinct camera identifiers and independent session associations.

Ensure the fixture does not accidentally share tracking state across cameras.

Do not connect to unauthorized institutional cameras.

---

## 18. Test concurrency incrementally

Start with one camera.

Then test two simultaneous cameras.

Test additional cameras only if resource measurements indicate adequate headroom.

For each concurrency level, record:

- Number of active cameras.
- Per-camera observation FPS.
- Aggregate throughput.
- Per-camera processing latency.
- P95 latency where applicable.
- Peak memory.
- Memory pressure.
- Swap growth.
- Queue growth.
- Frame drops.
- Database write rate.
- Storage growth.
- Report generation success.
- Camera reconnection behavior.

Stop increasing concurrency when the system demonstrates sustained overload, unsafe memory pressure or unacceptable observation latency.

Do not crash the development machine to establish its maximum capacity.

---

## 19. Implement safe capacity controls

Where missing, implement:

- Configurable maximum concurrent monitoring sessions.
- Bounded worker pools.
- Resource-aware admission control.
- Clear queued or rejected session states.
- Fair camera scheduling.
- Backpressure.
- Resource warnings.
- Safe shutdown.
- Graceful overload handling.

Do not silently accept unlimited cameras.

Do not allow one camera to starve every other camera.

Do not present queued or degraded monitoring as normal full-coverage monitoring.

Document measured sustainable camera capacity for the development machine.

---

# PHASE 5 — SUSTAINED MONITORING AND FAILURE RECOVERY

## 20. Conduct practical endurance tests

The latest reported MPS interruption test lasted 65.86 seconds.

That is not sufficient to establish long-running reliability.

Conduct staged endurance tests, subject to available execution time and storage:

- 15-minute monitoring test.
- 30-minute monitoring test.
- Full 55-minute lecture test.
- 110-minute consecutive lecture or practical test.
- Longer multi-hour test where feasible.

Record actual wall-clock duration separately from simulated lecture duration.

Do not claim completion of tests that were interrupted or never executed.

If execution limits prevent longer tests, document exact commands and resume instructions.

---

## 21. Monitor resource growth

During endurance testing, periodically record:

- Process memory.
- System memory pressure.
- Swap usage.
- CPU usage.
- MPS usage where measurable.
- Active worker count.
- Thread count.
- Open file descriptors.
- Database connections.
- Queue depth.
- Database growth.
- Filesystem growth.
- Evidence file count.
- Temporary file count.

Investigate persistent growth.

Distinguish normal database accumulation from memory leaks.

Correct demonstrated leaks.

---

## 22. Test camera failure scenarios

Use controlled fixtures to simulate:

- Brief stream interruption.
- Extended stream interruption.
- RTSP server restart.
- FFmpeg process termination.
- Camera authentication failure.
- Decoder failure.
- Invalid frames.
- Timestamp discontinuity.
- Repeated reconnection failure.

Verify:

- Bounded reconnection behavior.
- No unbounded retry loops.
- No duplicate sessions.
- Preservation of valid observations.
- Correct missing-footage intervals.
- Correct camera status.
- Correct report uncertainty.
- Recovery after reconnection.

Never convert disconnected-camera intervals into confirmed teacher absence.

---

## 23. Test application and database failures

Use isolated test environments to simulate:

- Application restart during monitoring.
- Scheduler restart.
- Database connection interruption.
- Database transaction failure.
- Report-generation failure.
- Evidence-write failure.
- Low-storage rejection.
- Interrupted upload.
- Worker cancellation.

Verify restart recovery and idempotency.

Do not perform destructive tests against the user's active database.

Use the existing test database and controlled fixtures.

---

## 24. Verify consecutive lecture transitions

Test consecutive lecture windows sharing the same camera.

Include:

- Same scheduled teacher continuing.
- Different scheduled teachers.
- Previous lecturer remaining in the room.
- Incoming lecturer.
- Ambiguous transition.
- Cancelled lecture.
- Institutional closure date.
- Effective-dated schedule change.
- Application restart near a lecture boundary.

Ensure each lecture receives independent schedule association, canonical duration and report lifecycle.

Preserve physical tracking continuity only where justified.

Do not equate schedule association with verified teacher identity.

---

# PHASE 6 — REPORT AND EVIDENCE ACCEPTANCE

## 25. Verify end-to-end report generation

Do not restrict verification to isolated evaluator tests.

Run actual monitoring sessions through:

Camera or recording → inference → tracking → temporal state → persisted canonical timeline → exception report → evidence → frontend → export.

Verify automatic Class Start and Early End reports.

Ensure reports are generated from the persisted authoritative timeline.

Do not introduce duplicate calculations.

---

## 26. Preserve mandatory canonical examples

Example A:

- Scheduled duration: 3,300 seconds.
- Presence: 2,580 seconds.
- Absence: 720 seconds.

Example B:

- Scheduled lecture: 09:00–09:55.
- Departure: 09:41.
- Return: 09:48.
- Temporary absence: 420 seconds.
- Presence: 2,880 seconds, assuming confirmed presence throughout all remaining intervals.
- Final early departure: zero seconds.

Example C:

- Scheduled lecture: 09:00–09:55.
- Arrival: 09:07.
- Temporary departure: 09:41.
- Return: 09:48.
- Presence: 2,460 seconds.
- Absence: 840 seconds.
- Arrival delay: 420 seconds.
- Delay beyond five-minute grace: 120 seconds.
- Temporary absence: 420 seconds.
- Final early departure: zero seconds.

For all examples, verify exact reconciliation.

Grace periods must never inflate physical presence.

---

## 27. Report lifecycle verification

Verify:

- Pending reports.
- Provisional reports.
- Finalized reports.
- Superseded reports.
- Corrected outcomes.
- Duplicate prevention.
- Policy snapshot immutability.
- Event timestamps.
- Generation timestamps.
- Model provenance.

Test repeated scheduler ticks, restarts and camera reconnections.

Do not finalize a did-not-return outcome before the relevant monitoring period closes.

Do not produce future events relative to generation time.

---

## 28. Evidence integrity

Verify that each evidence frame belongs to:

- Correct camera.
- Correct session.
- Correct recording.
- Correct source timestamp.
- Correct report.
- Correct presence state.

Verify actual bounding-box coordinates.

Preserve separate person and teacher-role confidence.

Do not display fabricated bounding boxes.

Do not expose private filesystem paths.

Test evidence availability after retention dry-runs and isolated cleanup.

Ensure required published evidence is preserved.

---

## 29. Export consistency

Verify PDF, CSV and JSON exports against the same report payload.

Check:

- Correct scheduled timestamps.
- Correct arrival and departure estimates.
- Correct temporary absence duration.
- Correct final early departure.
- Correct presence duration.
- Correct uncertainty duration.
- Correct missing-footage duration.
- Correct policy snapshot.
- Correct evidence metadata.
- Correct identity-verification disclaimer.

Inspect actual rendered PDF output.

Test long teacher names, long room names, multiple evidence frames and missing evidence.

Do not claim PDF visual verification without inspecting the generated PDF.

---

# PHASE 7 — SECURITY HARDENING

## 30. Perform structured security review

Audit the existing application against applicable web-application security principles.

Review:

- Authentication.
- Authorization.
- Session management.
- Password storage.
- Login rate limiting.
- CSRF.
- XSS.
- SQL injection.
- Path traversal.
- File upload security.
- SSRF.
- Sensitive data exposure.
- Secret management.
- Dependency vulnerabilities.
- Audit logging.
- Backup protection.
- Evidence protection.

Only test the user's authorized local application and controlled fixtures.

Do not perform intrusive testing against external institutional systems.

---

## 31. Authentication verification

Preserve login-only administration.

Do not add public signup.

Verify:

- Secure password hashing.
- Session expiration.
- Logout invalidation.
- Session rotation where applicable.
- Cookie flags.
- CSRF protection.
- Login throttling.
- Account provisioning.
- Disabled account handling.
- Admin authorization.
- Super-admin authorization.
- Recent-authentication enforcement.
- Secure bootstrap.
- Audit logging.

Ensure development-only HTTP cookie settings are not accepted as production security configuration.

Do not commit credentials.

---

## 32. Object-level authorization

Verify access controls for:

- Reports.
- Evidence.
- Uploaded recordings.
- Annotated videos.
- Camera streams.
- Monitoring sessions.
- Exports.
- Backups.
- Timetable administration.
- Policy editing.
- Storage management.

Test unauthenticated access.

Test authenticated users without sufficient privileges.

Test invalid and unrelated object identifiers.

Do not rely solely on authentication checks where object-level authorization is required.

---

## 33. Private evidence protection

Ensure private CCTV footage and evidence cannot be accessed through unrestricted static paths.

Audit:

- Direct static-file access.
- Protected evidence routes.
- Path normalization.
- Encoded path traversal.
- Symbolic links.
- Cross-session references.
- Invalid evidence identifiers.
- Redirects.
- Unauthorized exports.
- Cache-control behavior.

Use controlled test files.

Do not expose real private evidence during testing.

---

## 34. Camera and media security

Verify:

- Camera URL validation.
- Credential protection.
- Approved network configuration.
- RTSP authentication.
- Secret redaction.
- FFmpeg command construction.
- Media URL restrictions.
- Malformed video handling.
- Upload-size enforcement.
- Disk-reserve enforcement.
- Temporary-file cleanup.

Support legitimate private-network institutional cameras through explicitly configured authorization controls.

Do not weaken network protections merely to make local tests pass.

---

## 35. Dependency and configuration audit

Inspect Python and JavaScript dependencies.

Where existing tooling supports it, run dependency vulnerability checks.

Record:

- Package.
- Installed version.
- Relevant vulnerability.
- Applicability.
- Proposed remediation.
- Compatibility impact.

Do not perform indiscriminate dependency upgrades.

Do not replace stable computer-vision dependencies without compatibility testing.

Verify production configuration does not expose:

- Debug mode.
- Default credentials.
- Insecure cookies.
- Unrestricted CORS.
- Private filesystem directories.
- Database credentials.
- Camera credentials.
- Development-only endpoints.

---

# PHASE 8 — STORAGE AND OPERATIONAL RELIABILITY

## 36. Measure current storage utilization

Inspect:

- PostgreSQL database size.
- Observation table size.
- Index sizes.
- Uploaded recordings.
- Generated outputs.
- Annotated videos.
- Evidence frames.
- Benchmark artifacts.
- Model weights.
- Temporary files.
- Backups.

Report database and filesystem usage separately.

Identify actual storage-growth sources.

Do not delete user data automatically.

---

## 37. Verify retention policies

Preserve opt-in retention.

Test using isolated fixtures.

Verify retention:

- Excludes active sessions.
- Preserves published reports.
- Preserves required evidence.
- Preserves security audit logs.
- Preserves protected configuration.
- Preserves required benchmark artifacts.
- Produces an accurate dry-run.
- Records actual cleanup outcomes.
- Is idempotent.
- Handles partial failures safely.

Do not run destructive cleanup against the user's actual recordings.

---

## 38. Backup and disaster recovery

Verify existing backup and restore tooling.

Use an isolated database for actual restoration.

Confirm restoration of:

- Administrative accounts.
- Classrooms.
- Cameras.
- Timetable configuration.
- Monitoring policies.
- Relevant reports.
- Security audit records.

Verify backup checksums.

Document which filesystem assets require separate backup.

Do not imply that a PostgreSQL dump automatically backs up external video and evidence files.

Create a practical disaster-recovery procedure.

---

# PHASE 9 — INSTITUTIONAL PILOT DEPLOYMENT

## 39. Prepare deployment architecture

Document the current recommended deployment architecture.

Include:

- ClassPulse application.
- PostgreSQL.
- Monitoring workers.
- Camera connections.
- Model storage.
- Evidence storage.
- Reverse proxy.
- HTTPS.
- Administrative access.
- Backup storage.
- Logging.
- Health checks.

Use existing architecture where sufficient.

Do not introduce Kubernetes or unnecessary distributed infrastructure.

Clearly distinguish the MacBook development environment from an institutional deployment environment.

---

## 40. Prepare camera onboarding workflow

Document the requirements for adding an approved institutional camera.

Include:

- Classroom identifier.
- Camera identifier.
- Authorized RTSP endpoint.
- Credentials.
- Network reachability.
- Stream codec.
- Resolution.
- Frame rate.
- Camera field of view.
- Doorway visibility.
- Classroom coverage.
- Timestamp behavior.
- Schedule association.
- Monitoring policy.

Do not require manual annotation.

Allow optional camera configuration where needed.

Do not access institutional cameras without authorization.

---

## 41. Camera suitability diagnostics

Where feasible, implement or improve automatic camera diagnostics for:

- Stream availability.
- Effective resolution.
- Effective frame rate.
- Decode stability.
- Image brightness.
- Excessive blur.
- Frozen frames.
- Timestamp discontinuities.
- Observation coverage.
- Reconnection behavior.

Clearly distinguish technical camera health from teacher-role detection accuracy.

Do not claim that an online camera necessarily provides adequate teacher visibility.

---

## 42. Prepare pilot acceptance checklist

Create a practical institutional pilot checklist covering:

- Authorized camera access.
- Network connectivity.
- Camera suitability.
- Timetable import.
- Classroom mapping.
- Administrator provisioning.
- Monitoring policies.
- Storage configuration.
- Retention configuration.
- Backup configuration.
- One-camera monitoring.
- Simultaneous-camera monitoring.
- Full lecture monitoring.
- Consecutive lecture monitoring.
- Report generation.
- Evidence access.
- Export verification.
- Failure recovery.
- Privacy and governance approval.
- Institutional acceptance.

Mark items requiring actual institutional access as pending external validation.

Do not fabricate completion.

---

## 43. Reporting safeguards for institutional use

Ensure reports clearly communicate:

- Detected teacher role.
- Scheduled teacher.
- Unverified observed identity.
- Confirmed presence.
- Inferred presence.
- Uncertain intervals.
- Missing footage.
- Applicable policy.
- Evidence quality.
- Provisional or finalized status.

Do not allow insufficient evidence to produce unsupported definitive disciplinary conclusions.

Treat ClassPulse as a monitoring and decision-support system until institutional validation establishes its suitability for the intended use.

---

# PHASE 10 — FINAL RELEASE CANDIDATE VERIFICATION

## 44. Full regression suite

Run all relevant tests, including:

- Existing 277-test baseline.
- Canonical presence.
- Canonical reports.
- Teacher-role inference.
- Physical tracking.
- Timetable.
- Scheduler.
- Consecutive lecture transitions.
- Camera interruption.
- Restart recovery.
- PostgreSQL.
- MediaMTX and FFmpeg RTSP.
- Authentication.
- Authorization.
- Evidence security.
- Upload security.
- Exports.
- Retention.
- Backup and restore.
- Newly implemented regression tests.

Preserve all legitimate existing tests.

Do not remove tests to achieve a passing result.

Do not weaken production safeguards.

---

## 45. Final static analysis

Run:

- Pyright using the same baseline configuration.
- Python compilation.
- JavaScript syntax checks.
- Existing linting tools.
- Git diff checks.

Report before and after diagnostic counts.

Document all remaining diagnostics individually or by justified category.

Do not claim zero errors unless the actual tools report zero.

---

## 46. Final browser verification

Use Playwright or existing browser tooling.

Verify actual running pages:

- Login.
- Dashboard.
- Live monitoring.
- Studio.
- Cameras.
- Classrooms.
- Timetable.
- Reports.
- Policy administration.
- Data and Storage Management.

Use:

- 1440 × 900.
- 1280 × 800.
- 768 × 1024.
- 390 × 844.

Check:

- Urbanist font loading.
- Responsive layout.
- No unintended horizontal overflow.
- Monitoring state updates.
- Report lifecycle updates.
- Camera status.
- Evidence rendering.
- Loading states.
- Error states.
- Export functionality.
- Authentication redirects.
- No unexpected page errors.
- No unexpected HTTP 5xx responses.

Inspect actual rendered screenshots.

Do not claim browser verification based only on API requests.

---

## 47. Release acceptance gates

Classify each gate as PASS, FAIL, PARTIAL or BLOCKED.

Required engineering gates:

- Full regression suite passes.
- No unresolved critical runtime defects.
- No unresolved known critical authorization defects.
- Canonical duration reconciliation passes.
- Report lifecycle tests pass.
- Camera interruption recovery passes.
- Restart recovery passes.
- Backup and isolated restore passes.
- Evidence protection passes.
- Storage safeguards pass.
- Browser verification passes.
- Sustainable development-machine camera capacity measured.
- Actual endurance-test duration documented.
- Deployment documentation completed.

Separate external acceptance gates:

- Approved institutional camera network.
- Actual institutional camera suitability.
- Institutional simultaneous-camera capacity.
- Sustained field operation.
- Independent real-world teacher-role accuracy.
- Institutional privacy and governance approval.
- Institutional acceptance.

Do not mark external gates as passed without evidence.

Do not claim production readiness when required gates remain blocked.

---

## 48. Documentation requirements

Update existing documents rather than creating unnecessary duplicates.

Maintain:

- `docs/FINAL_IMPLEMENTATION_PLAN.md`
- `docs/FINAL_ACCEPTANCE_REPORT.md`
- `docs/IMPLEMENTATION_PROGRESS.md`
- Existing code-quality documentation.
- Existing deployment documentation.

Where equivalent documentation is missing, create:

- `docs/PERFORMANCE_BENCHMARK.md`
- `docs/MULTI_CAMERA_CAPACITY.md`
- `docs/SECURITY_REVIEW.md`
- `docs/INSTITUTIONAL_PILOT_GUIDE.md`
- `docs/DISASTER_RECOVERY.md`
- `docs/RELEASE_ACCEPTANCE_CHECKLIST.md`

Include actual measurements, commands, test results, limitations and resume points.

Do not generate lengthy documentation that duplicates existing content.

---

## 49. Git and interruption recovery

Create coherent local commits after verified phases.

Do not push to origin without explicit authorization.

Do not commit:

- Private footage.
- Evidence images.
- Database backups.
- Credentials.
- Secrets.
- Unauthorized datasets.
- Large generated artifacts.

Maintain an exact progress log containing:

- Starting commit.
- Current phase.
- Completed work.
- Modified files.
- Tests executed.
- Test results.
- Running tasks.
- Remaining work.
- Latest local commit.
- Exact resume command.

If interrupted by execution limits, context limits or environment failure, preserve completed work and record the exact next action.

Do not repeatedly rerun completed expensive benchmarks without a reason.

---

## 50. Execution instructions

Begin actual repository inspection and implementation immediately.

Execute phases sequentially where dependencies require it.

Parallelize independent tests only when the MacBook's resource limits permit.

Do not stop after writing an audit.

Do not stop after generating another implementation plan.

Do not stop because manual annotation is unavailable.

Do not introduce unnecessary features.

Do not perform destructive operations against the user's real database or recordings.

Request user input only for genuine external dependencies, missing credentials, institutional authorization or destructive operations.

Continue all independent work while documenting blocked items.

---

## 51. Final completion report

At completion, provide:

### Repository

- Starting commit.
- Final commit.
- Branch.
- Working-tree status.

### Code quality

- Initial Pyright diagnostics.
- Final Pyright diagnostics.
- Genuine defects corrected.
- Remaining diagnostics and justification.

### Detection

- Day25 comparison.
- Mar31 comparison.
- Benchmark results.
- Model changes.
- Teacher-role inference changes.
- Remaining accuracy limitations.

### Performance

- CPU throughput.
- MPS throughput.
- End-to-end FPS.
- Peak memory.
- P95 processing latency.
- Storage growth.
- Measured sustainable camera capacity.

### Reliability

- Actual endurance-test durations.
- Camera interruption results.
- Restart recovery results.
- Database failure results.
- Consecutive lecture results.

### Reporting

- Canonical reconciliation results.
- Automatic report generation results.
- Evidence integrity results.
- Export verification.

### Security

- Authentication findings.
- Authorization findings.
- Evidence protection findings.
- Dependency findings.
- Remaining security risks.

### Verification

- Total tests passed.
- Subtests passed.
- Failed tests.
- Static-analysis results.
- Browser verification results.

### Deployment

- Engineering readiness.
- Pilot readiness.
- External institutional blockers.
- Required institutional configuration.
- Exact next actions.

Do not claim independently verified college CCTV accuracy.

Do not claim unlimited camera capacity.

Do not claim complete security.

Do not claim production readiness without supporting acceptance evidence.

Begin Phase 1 now and continue through all technically justified remaining phases.
---

# CLASSPULSE — TRACK-AWARE TEMPORAL PRESENCE ESTIMATION AND CONFIDENCE FLUCTUATION CORRECTION

## 1. Primary objective

Fix the teacher-presence estimation instability in the existing ClassPulse system.

The user reports that teacher detection and physical tracking are working satisfactorily, but the presence monitoring system repeatedly fluctuates between YES, NO and N/A as teacher-role confidence changes, even when the tracker appears to be continuously following the same lecturer.

This is primarily a temporal inference, role persistence, tracking integration and duration-accounting investigation.

Do not unnecessarily replace the existing teacher detector.

Do not rebuild the application.

Do not introduce mandatory manual annotation.

The objective is to make the system use reliable physical tracking and accumulated teacher-role evidence to maintain stable, defensible presence estimates.

---

## 2. Current repository state

Repository:

`/Users/datalynx/Downloads/classpulse_starter`

Branch:

`main`

Latest reported stabilization commit:

`e5567de`

Previous relevant commits:

- `9b38daa`
- `35203b1`
- `6f01cd0`
- `731ad8c`

Latest reported verification:

- 280 pytest tests passed.
- 10 subtests passed.
- Pyright reduced from 108 diagnostics to zero.
- Python compilation passed.
- JavaScript syntax checks passed.
- Browser verification passed.
- Canonical reporting and secure exports implemented.
- Institutional timezone display corrected.
- Single-camera endurance test stopped at 211 seconds because of the host swap guard.

Preserve all verified functionality.

Do not weaken resource guards.

Do not revert existing security, scheduling, storage or reporting improvements.

---

## 3. User-observed defect

The user supplied a screenshot of the Studio Session Analysis & Presence Report for Day25.

Displayed results:

- Source duration: 8 minutes 1 second.
- Supported presence: 3 minutes 5 seconds.
- Direct presence: 3 minutes 5 seconds.
- Tracking-supported presence: 0 seconds.
- Uncertain duration: 4 minutes 56 seconds.
- Confirmed absence: 0 seconds.
- No Data: 0 seconds.
- Monitoring coverage: 100%.
- Presence ratio: 38%.

The timeline contains frequent transitions between supported presence and uncertainty.

The user reports that the lecturer remains physically tracked during many of these transitions.

The principal concern is that instantaneous teacher-role confidence changes may be overriding otherwise reliable physical tracking continuity.

Treat this as a hypothesis requiring source-level investigation.

Do not assume the teacher was physically present for the entire recording.

Do not force the reported duration to match a predetermined target.

---

## 4. Mandatory constraints

The user will not perform manual annotation.

Therefore:

- Do not request bounding-box annotation.
- Do not request temporal interval annotation.
- Do not block this engineering correction because independent ground truth is unavailable.
- Do not fabricate labels.
- Do not mark automated predictions as human-verified.
- Preserve existing optional annotation tooling.
- Use controlled synthetic observation sequences, existing authorized footage, tracking diagnostics and deterministic regression tests.

The absence of human annotation does not prevent testing whether the presence state machine incorrectly changes state when its inputs remain physically consistent.

However, it does prevent independently establishing real-world teacher-role accuracy.

Do not conflate these two issues.

---

# PHASE 1 — ROOT CAUSE INVESTIGATION

## 5. Recover actual repository context

Inspect:

- Git status.
- Current HEAD.
- `docs/IMPLEMENTATION_PROGRESS.md`.
- `docs/FINAL_IMPLEMENTATION_PLAN.md`.
- `docs/FINAL_ACCEPTANCE_REPORT.md`.
- `docs/RELEASE_ACCEPTANCE_CHECKLIST.md`.
- Existing Hybrid G3 implementation.
- Model configuration.
- Physical tracking implementation.
- Presence engine.
- Recorded analysis pipeline.
- Live monitoring pipeline.
- Studio frontend.
- Canonical report generation.
- Existing regression tests.
- Historical Day25 and Mar31 replay artifacts.

Identify actual implementation paths.

Do not assume filenames or function names without inspection.

---

## 6. Reproduce the exact Studio defect

Locate the authorized Day25 recording corresponding to the supplied screenshot.

Expected source duration is approximately 481.15 seconds.

Identify the actual analysis session that produced the displayed report, if available.

Record:

- Session ID.
- Source recording.
- Source checksum.
- Model version.
- Weight checksum.
- Inference profile.
- Inference device.
- Sampling rate.
- Teacher-role thresholds.
- Tracking configuration.
- Presence configuration.
- Application version.
- Report generation timestamp.

Determine whether the displayed report was generated using the latest commit or an older analysis session.

Check whether stale persisted report artifacts or an old running Uvicorn process explain differences from previous benchmark results.

Do not overwrite historical reports.

Generate a fresh isolated replay using the current code.

---

## 7. Trace the entire observation pipeline

Trace:

Person detector → ByteTrack → teacher-role classifier → primary teacher selection → temporal presence inference → persisted observations → canonical timeline → report aggregation → Studio status display.

For each relevant observation, record:

- Source timestamp.
- Frame index.
- Person-detection confidence.
- Teacher-role confidence.
- Physical tracking ID.
- Primary teacher selection.
- Bounding-box coordinates.
- Current-frame detection availability.
- Track age.
- Time since last real detection.
- Motion compatibility.
- Role evidence.
- Candidate competition.
- Role persistence status.
- Smoothed confidence, if available.
- Direct presence eligibility.
- Tracking-supported presence eligibility.
- Final presence state.
- State-transition reason.

Use a bounded diagnostic mode.

Do not enable unlimited verbose production logging.

Export compact diagnostic CSV or JSON artifacts under the existing ignored private audit directory.

---

## 8. Investigate zero tracking-supported duration

Determine why the report contains zero tracking-supported presence despite the user's observation that the teacher remains tracked.

Investigate:

- Tracking support disabled in the selected profile.
- Tracking support only permitted for stale tracks.
- Incorrect support eligibility conditions.
- Teacher-role confidence being reapplied after physical tracking validation.
- Incorrect primary-track matching.
- Track age being reset unexpectedly.
- Confidence smoothing being calculated but not consumed.
- Missing persistence fields.
- Incorrect serialization.
- Database field mismatch.
- Incorrect interval aggregation.
- Tracking-supported intervals being converted to uncertainty.
- Frontend label mismatch.
- Incorrect report reconstruction.
- Historical artifact reuse.

Trace the actual condition responsible.

Do not simply change a threshold without identifying the relevant logic.

---

## 9. Analyze presence transitions

For Day25 and Mar31, calculate:

- Total presence-state transitions.
- Direct presence to uncertainty transitions.
- Tracking-supported presence to uncertainty transitions.
- Uncertainty to presence transitions.
- Confirmed absence transitions.
- Short uncertain intervals.
- Long uncertain intervals.
- Median uncertain interval duration.
- Maximum uncertain interval duration.
- Transitions while the same physical track remains continuously observed.
- Transitions caused only by teacher-role confidence crossing a threshold.
- Transitions caused by actual detection loss.
- Transitions caused by contradictory role evidence.
- Transitions caused by camera or decoding failures.

Identify avoidable state oscillations separately from legitimate uncertainty.

---

# PHASE 2 — TRACK-AWARE PRESENCE ARCHITECTURE

## 10. Separate physical tracking and teacher-role inference

Maintain separate concepts for:

1. Person detection confidence.
2. Physical track continuity.
3. Instantaneous teacher-role confidence.
4. Accumulated teacher-role evidence.
5. Primary lecturer assignment.
6. Temporal presence state.

Do not treat these as interchangeable.

A low instantaneous teacher-role score does not automatically invalidate a previously established lecturer track.

A high person-detection confidence does not establish teacher role.

A stable numeric tracking ID does not guarantee physical identity.

A stale track without current observations must not count as direct presence.

---

## 11. Introduce teacher-role persistence

Inspect existing role persistence and hysteresis mechanisms before adding new ones.

Improve the existing implementation where possible.

Once a candidate has acquired the primary teacher role through sufficient evidence:

- Retain role assignment while physical continuity remains compatible.
- Maintain role evidence across normal confidence fluctuations.
- Permit currently observed, reliably tracked lecturer candidates to contribute tracking-supported presence.
- Accumulate contradictory evidence before invalidating an established role.
- Reevaluate the role when competing candidates become more plausible.
- Prevent indefinite role locking.

Role persistence must not be implemented as permanent trust in a numeric ByteTrack ID.

Require compatible physical observations and bounded evidence decay.

---

## 12. Implement asymmetric acquisition and maintenance thresholds

Use separate configurable conditions for:

- Initial teacher-role acquisition.
- Established teacher-role maintenance.
- Role invalidation.
- Candidate switching.

Initial acquisition should generally require stronger evidence than maintenance.

Evaluate experimental acquisition thresholds around 0.75–0.85 and maintenance thresholds around 0.45–0.65 where compatible with the actual model score semantics.

These are candidate ranges, not mandatory production settings.

Inspect existing confidence calibration and configuration.

Do not assume model scores are calibrated probabilities.

Do not globally lower teacher-detection thresholds merely to increase reported presence.

---

## 13. Implement time-based confidence smoothing

Evaluate time-aware smoothing of teacher-role evidence.

Potential implementation:

`alpha = 1 - exp(-delta_t / tau)`

`smoothed_score = alpha * current_score + (1 - alpha) * previous_score`

Use source timestamps.

Handle variable sampling rates.

Handle missing observations explicitly.

Do not substitute zero confidence for unavailable model output without justified semantics.

Reset or decay accumulated evidence appropriately when physical continuity is broken.

Evaluate smoothing time constants around 1–2 seconds as initial experiments.

Avoid excessive smoothing that delays genuine departure or role switching.

Preserve instantaneous confidence separately for evidence and diagnostics.

---

## 14. Validate physical continuity

Tracking-supported presence must require reliable physical continuity.

Consider existing evidence involving:

- Current-frame person detection.
- Bounding-box overlap.
- Motion prediction.
- Center displacement.
- Scale changes.
- Track age.
- Time since last real observation.
- Association quality.
- Competing tracks.
- Track fragmentation.
- Camera-specific movement constraints.

Use existing tracker information where available.

Do not introduce unnecessary heavyweight re-identification models.

Do not introduce facial recognition or biometric identity verification.

Do not allow matching numeric IDs to override incompatible motion.

---

## 15. Distinguish current tracking support from missing detections

Implement or preserve explicit evidence categories:

### Direct presence

Current observation provides sufficient teacher-role evidence.

### Tracking-supported presence

A previously established lecturer is currently observed and reliably tracked, but instantaneous teacher-role evidence is below the direct-presence threshold.

### Short-gap inferred continuity

The established lecturer is briefly unobserved, but bounded continuity inference is justified by surrounding evidence.

### Uncertain

Teacher role or physical continuity cannot be sufficiently established.

### Confirmed absence

Available evidence supports absence under the existing canonical absence semantics.

### No Data

The source footage or monitoring observation is unavailable.

Do not treat tracking-supported presence and unsupported stale-track prediction as equivalent.

If the current canonical schema combines tracking support and short-gap inference, preserve backward compatibility while adding explicit provenance or subcategories where appropriate.

Avoid double-counting.

---

## 16. Prevent confidence-only presence oscillation

A previously established lecturer with compatible current physical observations should not transition to uncertain solely because one instantaneous teacher-role score crosses below the acquisition threshold.

Implement evidence-supported temporal hysteresis.

Use elapsed time rather than frame count.

Consider:

- Minimum persistence duration.
- Consecutive contradictory evidence.
- Evidence decay.
- Candidate competition.
- Physical continuity quality.
- Recovery of teacher-role confidence.

Avoid adding arbitrary unconditional presence extension.

The system must still detect genuine role loss and departure.

---

## 17. Implement controlled role invalidation

An established teacher role must be reevaluated when:

- Physical continuity becomes incompatible.
- The track switches to another person.
- Contradictory role evidence persists.
- Another candidate becomes substantially better supported.
- The established candidate disappears beyond the permitted continuity window.
- The monitoring session crosses a lecture boundary requiring reassessment.
- The source becomes unavailable.

Do not allow role persistence to mask wrong-person tracking.

Do not retain teacher presence indefinitely.

---

# PHASE 3 — TEMPORAL PRESENCE STATE MACHINE

## 18. Consolidate the existing state machine

Reuse the existing canonical temporal presence architecture.

Do not introduce a competing duration engine.

Where appropriate, represent internal states equivalent to:

- SEARCHING.
- CANDIDATE_PROBATION.
- PRESENT_DIRECT.
- PRESENT_TRACK_SUPPORTED.
- TEMPORARILY_UNOBSERVED.
- DEPARTURE_PENDING.
- ABSENT_CONFIRMED.
- UNCERTAIN.
- NO_DATA.

Map these consistently to the existing public API and report categories.

Document transition conditions.

---

## 19. Required state behavior

SEARCHING:

- No established lecturer.
- Evaluate available candidates.
- Do not assign presence merely because a person is visible.

CANDIDATE_PROBATION:

- Accumulate teacher-role evidence.
- Evaluate physical continuity.
- Reject ambiguous or contradictory candidates.

PRESENT_DIRECT:

- Current teacher-role evidence satisfies direct-presence requirements.

PRESENT_TRACK_SUPPORTED:

- Lecturer role is established.
- Current person observation is physically compatible.
- Instantaneous teacher-role confidence may be lower.
- No sufficient contradictory evidence exists.

TEMPORARILY_UNOBSERVED:

- Current observation is temporarily unavailable.
- Apply bounded continuity inference only where justified.

DEPARTURE_PENDING:

- Evidence suggests a possible departure.
- Preserve event timing and uncertainty.
- Apply the configured departure confirmation policy.

ABSENT_CONFIRMED:

- Sufficient evidence supports absence.

UNCERTAIN:

- Teacher role or continuity cannot be established.

NO_DATA:

- Source observations are unavailable.

Do not convert all non-present states into absence.

---

## 20. Short detection-gap handling

Evaluate short-gap continuity windows around 1–3 seconds as experimental starting values.

Use a separately bounded maximum unsupported continuity window.

Handle:

- Temporary occlusion.
- Detector misses.
- Short tracking fragmentation.
- Brief processing interruptions.
- Reappearance of the same compatible person.

Do not bridge camera outages as ordinary tracking gaps.

Do not count a retained stale bounding box as a current observation.

Where retrospective recorded-video evidence supports a bounded gap, reconcile the gap through the canonical engine.

For live monitoring, distinguish provisional inference from subsequently finalized evidence.

---

## 21. Long-duration tracking support

Do not impose a short stale-track timeout on a lecturer who is still being genuinely detected and physically tracked.

These are different situations:

A. Teacher-role confidence is low, but the same lecturer is currently observed.

B. No current person observation exists and the tracker only predicts the old location.

Situation A may continue to support presence while sufficient role and continuity evidence remains.

Situation B must have a strict unsupported-continuity limit.

Implement this distinction explicitly.

This requirement is particularly important for the user's reported zero tracking-supported duration.

---

## 22. Preserve entry and exit accuracy

Do not confuse:

- First visible observation.
- Teacher-role acquisition.
- Arrival confirmation.
- Last visible observation.
- Tracking loss.
- Physical departure.
- Departure confirmation.

Use source timestamps.

Do not add the entire confirmation delay to actual presence duration.

Do not extend presence by the institutional grace period.

Do not infer physical classroom exit solely from leaving the camera field of view.

Preserve uncertainty bounds where entry or exit is not directly observable.

---

## 23. Temporary absence and return

Preserve existing support for:

- Temporary absence.
- Multiple departure and return cycles.
- Final early departure.
- Reacquisition.
- Provisional and finalized report lifecycle.

Confidence fluctuations alone must not create temporary absence events.

A real temporary departure must not be hidden by confidence smoothing or role persistence.

---

# PHASE 4 — CANONICAL DURATION OPTIMIZATION

## 24. Maintain one authoritative interval engine

Use the existing canonical presence timeline.

Ensure mutually exclusive intervals for:

- Direct presence.
- Tracking-supported or inferred presence.
- Confirmed absence.
- Uncertain.
- No Data.

If tracking-supported current observations and short-gap inference are represented separately internally, reconcile them without overlap.

The supported presence total must equal the union of eligible direct and supported intervals.

Do not count the same second twice.

---

## 25. Duration reconciliation

For every completed recording:

`source_duration = direct_presence + supported_non_direct_presence + confirmed_absence + uncertain + no_data`

Apply the actual existing schema names.

Use documented numerical tolerance.

For scheduled monitoring, reconcile against the scheduled interval after clipping.

For standalone recordings, reconcile against source duration.

Do not derive duration from raw frame count when reliable timestamps are available.

Do not use `last_seen - first_seen` as the authoritative presence duration.

---

## 26. Correct presence ratio semantics

Inspect the existing presence-ratio calculation.

Clearly distinguish:

- Supported presence divided by total source or scheduled duration.
- Monitoring coverage.
- Uncertainty coverage.
- Direct presence.
- Tracking-supported presence.
- Missing footage.

Do not present supported presence ratio as a verified physical attendance percentage when substantial uncertainty exists.

Preserve the current canonical denominator unless a demonstrated semantic defect requires correction.

Document any changes.

---

## 27. Optional evidence bounds

Where compatible with the current report contract, expose:

- Supported presence duration.
- Uncertain duration.
- Maximum potentially present duration within observed footage.

For example:

Supported presence: 185 seconds.

Uncertain: 296 seconds.

Confirmed absence: zero.

No Data: zero.

The uncertain duration is unresolved, not confirmed absence.

Do not present the maximum potentially present duration as actual presence.

Do not silently convert uncertain intervals into present intervals.

---

# PHASE 5 — STUDIO STATUS AND REPORT CONSISTENCY

## 28. Fix live presence indicator instability

Inspect the Studio frontend and live monitoring frontend.

Ensure the displayed presence state comes from the authoritative temporal presence engine.

Do not derive the displayed YES, NO or N/A independently from instantaneous confidence.

Do not allow bounding-box color thresholds to override presence state.

Separate:

- Instantaneous teacher-role confidence.
- Smoothed or accumulated role evidence.
- Physical tracking status.
- Temporal presence status.

Where appropriate, display:

- Present — Direct.
- Present — Tracking supported.
- Temporarily unobserved.
- Uncertain.
- Absent.
- No Data.

Use the existing design system.

Do not redesign the entire Studio page.

---

## 29. Preserve confidence visualization

The bounding-box confidence color may continue changing according to the existing confidence tiers.

However:

- A yellow bounding box does not automatically mean absence.
- A confidence score below the direct threshold does not automatically mean N/A.
- The primary lecturer's established role must be evaluated through temporal evidence.

Keep instantaneous confidence visible for transparency.

Do not artificially increase displayed confidence scores.

---

## 30. Synchronize all consumers

Verify consistent temporal presence states across:

- Studio analysis.
- Recorded video playback.
- Live monitoring.
- Progressive analysis.
- Interactive presence timeline.
- Session Analysis & Presence Report.
- Class Start Report.
- Early End Report.
- CSV export.
- JSON export.
- PDF export.
- Persisted canonical timeline.

All consumers must use the same authoritative presence semantics.

Remove duplicated frontend threshold logic where it causes inconsistency.

---

## 31. Improve report diagnostics

Preserve existing Urbanist report design.

Ensure the Session Analysis & Presence Report accurately displays:

- Supported presence.
- Direct presence.
- Tracking-supported presence.
- Confirmed absence.
- Uncertain duration.
- No Data.
- Source duration.
- Monitoring coverage.

If short-gap inferred continuity is distinct from current tracking support, provide a clear breakdown where appropriate.

Add concise explanations of uncertainty and tracking-supported presence.

Do not display sample evidence as real evidence.

---

# PHASE 6 — CONTROLLED REGRESSION TESTS WITHOUT ANNOTATION

## 32. Confidence fluctuation test

Create a deterministic observation sequence representing one previously established lecturer.

Maintain:

- Compatible physical tracking.
- Current-frame person detections.
- Stable physical continuity.
- No contradictory candidate evidence.

Vary instantaneous teacher-role confidence above and below the acquisition threshold.

Expected:

- Direct presence may transition to tracking-supported presence.
- Supported presence remains continuous where evidence justifies it.
- No false confirmed absence.
- No repeated unnecessary role reacquisition.
- No unsupported presence extension.

---

## 33. Confidence recovery test

Simulate:

- High-confidence lecturer acquisition.
- Temporary lower confidence.
- Continued reliable physical tracking.
- Confidence recovery.

Expected:

- Role assignment persists.
- Presence remains supported.
- Confidence recovery restores direct presence.
- No artificial arrival or departure events.

---

## 34. Genuine departure test

Simulate:

- Established lecturer.
- Valid presence observations.
- Genuine departure evidence.
- Subsequent absence.

Expected:

- Tracking-supported presence does not continue indefinitely.
- Departure timing is preserved.
- Confirmation policy is respected.
- Absence is represented correctly.
- No grace-period inflation.

---

## 35. Wrong-person track reuse test

Simulate:

- Established lecturer disappears.
- Tracker reuses the same numeric ID for another person.
- Motion or role evidence is incompatible.

Expected:

- Role inheritance is rejected.
- Unsupported presence is not counted.
- Candidate reassessment occurs.

---

## 36. Brief occlusion test

Simulate:

- Established lecturer.
- Brief detection loss.
- Compatible reappearance.

Expected:

- Bounded inferred continuity where justified.
- No unnecessary confirmed absence.
- No duplicate arrival event.
- No stale track counted as direct presence.

---

## 37. Prolonged detection loss test

Simulate:

- Established lecturer.
- Extended lack of current observations.
- No reliable reappearance evidence.

Expected:

- Unsupported continuity expires.
- State becomes uncertain or confirmed absent only when appropriate.
- Presence is not extended indefinitely.

---

## 38. Camera interruption test

Simulate:

- Established lecturer.
- Camera or RTSP interruption.
- Stream recovery.

Expected:

- Interruption is classified as No Data.
- No Data is not converted to presence or absence.
- Valid observations before and after interruption are preserved.

---

## 39. Competing candidate test

Simulate:

- Established lecturer.
- Another person with a temporarily higher teacher-role score.
- Reliable physical continuity of the established lecturer.

Expected:

- No immediate unjustified role switch.
- Candidate competition is evaluated over time.
- Genuine sustained contradictory evidence can still trigger reassignment.

---

## 40. Seated and moving lecturer test

Simulate confidence changes associated with:

- Sitting.
- Turning away.
- Walking.
- Partial occlusion.
- Movement among students.

Expected:

- Reliable physical continuity supports role persistence.
- No single posture is treated as mandatory teacher evidence.

---

## 41. Sampling-rate independence

Run equivalent temporal observation sequences at multiple sampling rates.

Verify:

- Comparable duration results.
- Comparable state transitions.
- Time-based smoothing.
- Time-based persistence.
- Correct source timestamp handling.

Do not implement thresholds that implicitly assume a fixed FPS.

---

## 42. Canonical duration regression

Preserve existing verified examples:

Example A:

- Scheduled duration: 3,300 seconds.
- Presence: 2,580 seconds.
- Absence: 720 seconds.

Example B:

- Presence: 2,880 seconds.
- Temporary absence: 420 seconds.
- Final early departure: zero.

Example C:

- Presence: 2,460 seconds.
- Absence: 840 seconds.
- Temporary absence: 420 seconds.
- Arrival delay: 420 seconds.
- Delay beyond grace: 120 seconds.
- Final early departure: zero.

All examples must continue passing.

---

# PHASE 7 — REAL RECORDING REPLAY AND CONFIGURATION SELECTION

## 43. Freeze baseline before modification

Use the actual current commit and model configuration.

Preserve baseline artifacts.

Do not overwrite existing historical reports.

Record the exact baseline replay commands.

---

## 44. Compare candidate temporal configurations

Evaluate a small, bounded set of configurations involving:

- Existing baseline.
- Asymmetric confidence thresholds.
- Time-aware smoothing.
- Role persistence.
- Tracking-supported presence.
- Bounded short-gap continuity.
- Combined justified configuration.

Avoid exhaustive expensive parameter searches on the MacBook M2.

Do not select configurations solely because they maximize presence duration.

Reject configurations that introduce wrong-person persistence or conceal genuine tracking loss.

---

## 45. Replay Day25 and Mar31

For each recording, compare baseline and candidate:

- Source duration.
- Direct presence.
- Tracking-supported presence.
- Short-gap inferred presence, if distinct.
- Total supported presence.
- Confirmed absence.
- Uncertain duration.
- No Data.
- Presence-state transition count.
- Confidence-only state transition count.
- Physical tracking fragmentation.
- Candidate switches.
- Initial acquisition latency.
- Longest unsupported continuity.
- Processing FPS.
- Peak memory.

Explain every substantial duration change.

Specifically investigate the Day25 report showing approximately 185 seconds supported presence and 296 seconds uncertainty.

Compare against historical Day25 reports only after verifying identical source and comparable configuration.

---

## 46. Produce transition-level evidence

For representative intervals where the baseline becomes uncertain but the candidate maintains supported presence, provide diagnostic evidence showing:

- Source timestamp range.
- Physical tracking ID.
- Current observation availability.
- Motion compatibility.
- Instantaneous role confidence.
- Accumulated role evidence.
- Baseline state.
- Candidate state.
- Reason for candidate state.

Also provide representative cases where the candidate correctly refuses to maintain presence.

Do not report only favorable examples.

---

## 47. Candidate acceptance criteria

Accept a temporal correction only when:

- Confidence-only oscillations are reduced in controlled tests.
- Currently observed reliable lecturer tracks can contribute tracking-supported presence.
- Stale tracks cannot contribute direct presence.
- Genuine departures remain detectable.
- Wrong-person role inheritance remains prevented.
- No Data semantics remain correct.
- Canonical durations reconcile.
- Report and frontend states remain consistent.
- Existing regression tests pass.
- Resource usage remains acceptable.

Do not require an arbitrary 90% or 100% presence ratio.

Do not claim measured real-world accuracy without independent ground truth.

---

# PHASE 8 — PERFORMANCE AND HARDWARE CONSTRAINTS

## 48. Keep temporal logic lightweight

Hardware:

- MacBook M2.
- 8 GB unified memory.
- 256 GB storage.

The current endurance test stopped at the host swap guard after 211 seconds.

Do not introduce another heavyweight inference model for this temporal correction unless absolutely justified.

Prefer lightweight per-track state, time-based smoothing, bounded evidence buffers and deterministic state transitions.

Keep memory usage bounded.

Do not retain every decoded frame in memory.

Do not create unnecessary duplicate recordings or model weights.

Preserve existing capacity and resource guards.

---

## 49. Benchmark temporal overhead

Measure:

- Additional per-observation processing time.
- Peak memory change.
- State-buffer size.
- Replay throughput.
- Database persistence overhead.
- Report-generation overhead.

Ensure the correction does not materially degrade the existing inference pipeline.

Document actual measurements.

---

# PHASE 9 — FINAL VERIFICATION

## 50. Full regression testing

Run:

- Existing 280-test baseline.
- New temporal stability tests.
- Canonical presence tests.
- Teacher-role tracking tests.
- Recorded analysis tests.
- Live monitoring tests.
- Report lifecycle tests.
- MediaMTX and FFmpeg RTSP fixture.
- Authentication and authorization tests.
- Export tests.
- Storage and retention tests.

Preserve all legitimate existing tests.

Run Pyright using the same configuration that previously reported zero diagnostics.

Run Python compileall.

Run JavaScript syntax checks.

Run Git diff checks.

Do not weaken safeguards to make tests pass.

---

## 51. Actual Studio browser verification

Safely restart the ClassPulse application if required.

Verify the running process uses the updated implementation.

Do not terminate unrelated processes.

Open the actual Studio page.

Analyze the authorized Day25 recording in a fresh session.

Verify:

- Correct model and profile.
- Teacher bounding-box rendering.
- Physical track continuity.
- Instantaneous confidence changes.
- Stable temporal presence where justified.
- Tracking-supported presence accounting.
- Interactive timeline.
- Report metrics.
- Evidence gallery.
- CSV and JSON exports.
- Annotated video behavior.

Check that the report modal and Studio status use the same canonical data.

Inspect actual screenshots.

Do not merely verify HTTP status codes.

---

## 52. Historical report preservation

Do not silently rewrite previously finalized reports.

If historical reports need recalculation, use an explicit reanalysis or versioned regeneration workflow.

Preserve:

- Original model version.
- Original policy snapshot.
- Original configuration.
- Original report artifact.
- New analysis provenance.

Clearly identify newly generated results.

---

## 53. Documentation and local commits

Update:

- `docs/IMPLEMENTATION_PROGRESS.md`
- `docs/FINAL_ACCEPTANCE_REPORT.md`
- Existing model and temporal architecture documentation.
- Existing release acceptance checklist.

Create a focused document if no equivalent exists:

`docs/TEMPORAL_PRESENCE_STABILITY_REPORT.md`

Include:

- Root cause.
- Exact affected code paths.
- Baseline configuration.
- Corrected architecture.
- State transition rules.
- Configuration experiments.
- Day25 comparison.
- Mar31 comparison.
- Transition-level evidence.
- Performance impact.
- Regression results.
- Remaining limitations.

Create coherent local Git commits.

Do not push to origin.

Do not commit private recordings or evidence.

---

## 54. Final completion report

Provide a concise but detailed report containing:

1. Exact root cause of presence fluctuation.
2. Exact reason tracking-supported presence was zero.
3. Whether stale report artifacts contributed to the problem.
4. Files and functions corrected.
5. New temporal presence logic.
6. Final configuration values.
7. Day25 before-and-after metrics.
8. Mar31 before-and-after metrics.
9. Presence-state transition counts.
10. Confidence-only transition counts.
11. Tracking-supported duration.
12. Confirmed absence and uncertainty.
13. Performance overhead.
14. Full test results.
15. Pyright results.
16. Browser verification.
17. Latest local commit.
18. Remaining limitations.

Do not claim that increased presence duration alone proves improved accuracy.

Do not request manual annotation.

Do not stop at an implementation plan.

Begin actual root cause investigation and implementation immediately.

The primary objective is stable, evidence-supported teacher presence estimation without sacrificing genuine departure detection, tracking integrity or uncertainty handling.
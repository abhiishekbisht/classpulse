# Recording completion and playback acceptance

Starting checkpoint `ba31b66`. Model weights, role thresholds, the production halo switch `suppress_unmatched_halos=False`, and original analysis artifacts were preserved.

## 01.mp4

The matched session is `a1c237f1-f3d6-496b-9425-871002d48dc2`. The declared source lasts 2388.8198 s. The last stored sample is 831.1303 s. The ledger assigns 831.2304 s to observed states and 1557.5894 s to No Data, yielding 34.8% coverage. The snapshot nevertheless recorded full source elapsed time and a completed lifecycle.

A separate FFmpeg decode with fatal-error handling reproduced invalid H.264 data at 831.2304 s. OpenCV exposed the decoder failure as a false read. The frame generator treated it as ordinary EOF, so inference raised no exception and finalization filled the remainder with No Data. The new boundary checks decoded source time against validated duration before finalization, flushes already collected observations, and records a `recording_decode` failure. The actual patched decoder replay emitted 8304 sampled packets and failed at 831.23 s of 2388.82 s. A full-duration rerun is blocked by corrupt input. Validate a repaired or replacement copy and start a new session. Continuation after the broken portion would require re-establishing inference and tracker history, so the existing session is preserved.

Historical reports with a missing tail remain downloadable and are displayed as incomplete in Studio and the summary list. An orphaned recorded worker is displayed as interrupted when there is no active owner.

## 34.mp4

Session `b56c60d9-8f70-4c5c-8441-15e09680bc45` has 26029 observations, 2605.5068 s source time, 1839.3403 s supported, 766.1665 s uncertain and zero missing footage or confirmed absence.

| Source PTS | Saved result | Matching picture |
| --- | --- | --- |
| 2051.852844 | Present, T4361, teacher score 0.907568, one person association | Lecturer at board |
| 2051.952944 | Present, T4361, teacher score 0.843446, current box | Last wide shot |
| 2052.053044 | Uncertain, temporarily unobserved, zero current person detections, no teacher score or box | Blackboard close-up |
| 2052.153144 and 2052.253244 | Same uncertain state and no current geometry | Blackboard close-up |

The inspected boundary is an edit rather than a source timestamp jump, visible-person detector miss, role-evidence expiration, or dropped browser overlay. The saved record does not explain every uncertain interval in the 43-minute source. Accurate source-time windowing and bounded playback overlays prevent an old box from visually carrying across a cut. Production recorded analysis no longer promotes a sustained stretch without teacher evidence to absence solely on that basis. Explicit calibrated departure evidence remains available.

Chrome checked Video Summaries as the default, the Class Start tab, and exact Studio seeks at 2051.97 and 2052.08. Debug frames, logs, and screenshots are under the ignored `private-data/audits/submission/` directory.

## Other boundaries

Legacy late-start and unattended records use the same eligibility rules in the Class Start list, detail and export. Recorded UI shows observation availability separately from processing progress and playback time. Recorded device requests accept CPU, MPS, and CUDA, falling back to CPU when the selected accelerator is unavailable. CUDA hardware was unavailable locally. Backup failure responses, cleanup results, and annotated-video responses omit internal file paths. MFA uses existing authenticator provisioning and now requires six ASCII digits for TOTP. The repository tracks no private key or runtime MFA key files. The runtime key is generated outside Git with owner-only permissions. No key was exported or rotated.

The reverse cut confirms a different reason for uncertainty. At 2066.967967 s the lecturer is visible, the saved teacher score is 0.884245, and there is one detection. The role decision remains `insufficient_teacher_evidence` during reacquisition, with no canonical primary box. Direct presence resumes at 2067.568567 s. A high instantaneous score after a cut does not bypass role acquisition. The scene cut and reacquisition account for the 155 uncertain observations beginning at 2052.053044 s.

Verification passed with 315 tests and 10 subtests using real loopback RTSP and isolated PostgreSQL. The final focused group passed 11 tests. The final Chrome pass also verified that 01 is shown as incomplete and its saved report still opens.

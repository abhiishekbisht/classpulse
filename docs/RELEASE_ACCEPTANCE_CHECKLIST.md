# Release acceptance

## Engineering gates

| Gate | Status | Evidence |
| --- | --- | --- |
| Full regression suite | PASS | 280 tests and 10 subtests with real loopback RTSP and isolated PostgreSQL. |
| Known critical runtime defects | PARTIAL | Local workflows passed. Host pressure stopped endurance before the acceptance duration. |
| Known critical authorization defects in tested paths | PASS | Authentication, MFA, CSRF, authorization, evidence, Host, and Origin checks. Institution-scoped access remains a deployment decision. |
| Canonical reconciliation | PASS | A, B, and C balance to 3,300 seconds. Example C matched persisted details and PDF, CSV, and JSON. |
| Report lifecycle | PASS | Provisional departure, confirmed return, report identity, repeated finalization, and review transitions. |
| Camera interruption recovery | PASS | Real loopback reconnect baseline and current RTSP regression. Missing footage is accounted for separately. |
| Restart recovery | PASS | Scheduled job resume and interrupted report finalization verified in regression. Host power-loss testing remains outstanding. |
| Backup and isolated restore | PASS | Real PostgreSQL backup and atomic restore, with six pre- and post-restore table row counts compared. |
| Evidence protection | PASS | Authenticated paths, validated hashes, session linkage, and missing or invalid artifact regressions. |
| Storage safeguards | PASS | Reserve, retention preview and apply fixtures, recent auth, active-session protection, and restore target guard. |
| Browser acceptance | PARTIAL | Chrome verified seven running pages and the policy dialog at four widths, including sign-in redirect, local time display, Urbanist, no root overflow, and PDF download. A separate loopback check verified input validation, camera connect and disconnect, and the missing-evidence state. Browser display of live reconnection and matched captured evidence remains open. |
| Sustainable development capacity | BLOCKED | One-camera run hit the swap-growth limit. Two-camera escalation awaits a stable single-camera run. |
| Actual endurance duration documented | PASS | 211.13 wall seconds of the 900-second target. |
| 15-minute endurance | FAIL | The resource guard stopped the attempted run. |
| Deployment and recovery documentation | PASS | [Pilot guide](INSTITUTIONAL_PILOT_GUIDE.md), [security](SECURITY.md), and [recovery](DISASTER_RECOVERY.md). |

## External acceptance gates

| Gate | Status |
| --- | --- |
| Approved institutional network, HTTPS, credentials and camera assignment | BLOCKED |
| Actual camera suitability and simultaneous capacity | BLOCKED |
| Sustained field operation and institutional restore rehearsal | BLOCKED |
| Independently measured real-world teacher-role accuracy | BLOCKED |
| Institutional privacy, retention and software/model licensing approval | BLOCKED |
| Institutional acceptance | BLOCKED |

The local release candidate is useful for staged verification. Field rollout requires the applicable engineering and institutional gates.

## Temporal presence follow-up

- PASS. **287 tests and 10 subtests**, unchanged Pyright policy at **0 errors**, and actual Studio, report, and annotated-video checks using genuine cached Day25 detector data in isolation.
- PARTIAL. A fresh 10 FPS Day25 neural run stopped at the host swap guard with 1,850 observations. The frozen and corrected 5 FPS cached replays completed. The capacity and field-accuracy gates remain unchanged.

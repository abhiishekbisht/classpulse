# ClassPulse code quality report

## Cause and editor configuration

VS Code user settings used `python.analysis.typeCheckingMode: strict`. No tracked workspace or Pyright configuration existed at `1235eef`. The local VS Code workspace state recorded the project's existing `.venv/bin/python` (Python 3.11.18). That verified interpreter already worked, so changing it would not resolve the diagnostics. The installed Pylance version was 2026.4.1.

Pyright reproduced 264 strict diagnostics in `analysis_report.py`. Heterogeneous report dictionaries were inferred as unions of strings, numbers, lists, and nullable mappings. Repeated lookups then generated cascades. Unannotated legacy research code and test fixtures accounted for many project-wide signals. Real findings included an unavailable calibration loader, optional values used without guards, implicit session members and a removed exam module import from a historical benchmark helper.

## Measured diagnostics

The pinned checker is Pyright 1.1.407. Each comparison included application source, tests, scripts, research modules, and migrations. Earlier revisions were read from temporary archives using the same interpreter. Pylance and the CLI may show different workspace totals.

| Revision and check | Errors |
| --- | ---: |
| 86e46ef, strict | 6583 |
| 518538a, strict | 7222 |
| 1235eef, strict | 7825 |
| After Phase 14A, strict | 6620 |
| 1235eef, basic | 530 |
| 1235eef, standard | 551 |
| After Phase 14A, workspace policy | 173 |

Strict checks in `analysis_report.py` decreased from 264 to 71; the workspace policy reports no errors there. The usable comparison for the workspace is standard mode, whose rule set matches basic plus the explicit unbound-variable error used here. The new presence contract additionally runs in strict mode. Type checking stays enabled for the included source and tests.

| Root category | 1235eef standard | Phase 14A workspace |
| --- | ---: | ---: |
| Function or value contract | 330 | 53 |
| Import or library interface | 7 | 4 |
| Optional value or initialization | 214 | 116 |

The remaining diagnostics are visible and the checker exits 1. They include optional values in older test fixtures and legacy modules, research helper contracts, and mismatches between third-party typing declarations and dynamic interfaces. Zero project-wide diagnostics is still pending. All priority application modules in this batch are clear under the workspace policy. There were no unresolved imports under this policy in the verified environment. The optional historical research reader dependency is pinned in `requirements-research.txt`; no existing ML package was upgraded.

## Changes

Typed the canonical observation, interval, ledger, and report payloads. Declared runtime session members and guarded optional shape, timestamp and API values. Used a validated Ultralytics prediction boundary, typed confidence tiers, public OpenCV and ReportLab APIs, and a concrete FastAPI HTTP connection type shared by HTTP and WebSocket handlers. Removed the stale import and unused patch for the removed exam runner. Tests retained their behavior.

Modified source and tests: `classpulse/analysis_report.py`, `classpulse/annotator.py`, `classpulse/auth.py`, `classpulse/calibration.py`, `classpulse/core/config.py`, `classpulse/detectors.py`, `classpulse/evidence.py`, `classpulse/frame_folder.py`, `classpulse/fusion.py`, `classpulse/intelligence.py`, `classpulse/policy.py`, `classpulse/presence.py`, `classpulse/progressive.py`, `classpulse/punctuality.py`, `classpulse/recording_video.py`, `classpulse/server.py`, `classpulse/session.py`, `classpulse/tracking.py`, `classpulse/webcam.py`, `ml/benchmark_release.py`, `tests/test_canonical_presence.py`, `tests/test_role_intelligence.py`.

Added `.vscode/settings.json`, `pyrightconfig.json`, `scripts/typecheck.sh` and `requirements-research.txt`.

## Reproduction and verification

- `scripts/typecheck.sh --outputjson` reports the workspace counts above. Archive comparisons used `pyright --project <revision-config> --pythonpath "$PWD/.venv/bin/python" --outputjson`.
- `.venv/bin/python -m compileall -q classpulse tests scripts ml migrations` passed.
- `node --input-type=module --check` passed for every Studio JavaScript module in `classpulse/static/js`.
- `git diff --check` passed.
- Phase 14A targeted regressions: **104 passed, 3 subtests passed**. The final role-check group passed all **34 tests**.
- The detailed diagnostic JSON and per-file, severity, rule and category groups are stored under `private-data/audits/canonical_phases_15_19/`.

## Recovery static-analysis checkpoint — 2026-12-18

- Workspace Pyright policy: 117 files analyzed, 22 affected files, 92 errors.
- Strict Pyright policy under the same include/exclude scope: 117 files analyzed, 102 affected files, 6,767 errors.
- Strict and workspace counts are not directly comparable to older archived strict counts because historical comparisons used revision-specific project roots and source states.
- The workspace total decreased from 161 to 92 after genuine production typing repairs. The remaining 92 diagnostics are concentrated in test fixtures, research/benchmark modules, and dynamic third-party interfaces.
- Machine-readable workspace and strict outputs should be regenerated with `scripts/typecheck.sh --outputjson` and the temporary strict project pattern recorded in this file.

## Final readiness follow-up

The matched Pyright 1.1.407 workspace-policy comparison used the same Python 3.11 environment and source scope at `6f01cd0` and the final candidate. It reported **108 existing errors** in each. The final check covered 131 files compared with 128 at the baseline. Diagnostic signatures matched by relative path, rule, and message. Python compilation, all Studio JavaScript module syntax checks, and `git diff --check` passed. The final RTSP suite passed **274 tests and 10 subtests** with two dependency deprecation warnings.

The calendar, evidence, and maintenance follow-up retained the same **108** existing Pyright errors with zero new signatures. The full suite passed **277 tests and 10 subtests**. The final targeted group passed **16 tests** after the typing and browser form adjustments.

## Stabilization from `9b38daa`

The unchanged `pyrightconfig.json` includes `classpulse`, `tests`, `scripts`, `ml`, and `migrations`. It excludes caches, the virtual environment, private data, and artifacts. It uses workspace basic mode and the existing strict scope for `classpulse/presence.py`. With Pyright **1.1.407** and the project’s **Python 3.11.18**, the baseline was **108 errors**, zero warnings. The first stabilization checkpoint reached **0 errors and 0 warnings**. Raw diagnostics and an individual categorized inventory are in `private-data/audits/stabilization/`.

| Diagnostic rule | Baseline |
| --- | ---: |
| Optional subscript and member access | 52 |
| Argument contract | 16 |
| Possibly unbound variable | 15 |
| Attribute access | 13 |
| Call contract | 6 |
| Private import | 2 |
| Assignment, operator, optional operand, and return contract | 4 |

The baseline grouped by source directory was 75 test fixture diagnostics, 18 ML and research diagnostics, 9 application diagnostics, and 6 launcher diagnostics. Fixes narrowed nullable values before use, declared stable result shapes, used SQLAlchemy’s cursor result for deletion counts, and corrected PostgreSQL identifier composition and argument handling in the evaluation launcher. The existing model and inference settings were preserved. **149 targeted tests and 3 subtests passed** against the isolated test database.

The stabilization integration ran Pyright over 133 files using the unchanged configuration. It reported **0 errors, 0 warnings**. Compilation, JavaScript module syntax checks and `git diff --check` passed. The live RTSP regression retained two upstream TestClient deprecation warnings.

## V4 recovery revalidation

The recovery check used pinned Pyright **1.1.407** and the current `pyrightconfig.json`. The five changed Python files report **0 errors and 0 warnings**. The full configured workspace analyzed 141 files and reports one `reportPossiblyUnboundVariable` diagnostic at `tests/test_fresh_acquisition_safety.py:163` (`dec`); that file is unchanged by the V4 recovery. Python compilation, JavaScript syntax checks, and `git diff --check` passed. The post-change full MediaMTX/FFmpeg suite passed **310 tests and 10 subtests** with two dependency deprecation warnings; the captured log is `private-data/audits/v4/recovery/pytest_full.log`. The RTSP fixture now sends a one-second GOP so new test readers can decode before the existing three-second timeout. The earlier V4 checkpoint recorded 0 workspace diagnostics; use this recovery run's explicit one-diagnostic result until that separate test fixture is resolved.

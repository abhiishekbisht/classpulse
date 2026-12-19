# Phase V4 — Field Accuracy Evaluation & Experiment Register

**Date:** 2026-12-19
**Frozen Baseline Commit:** `2e35d5c` on `main` (Hybrid G3 + Temporal Presence Engine V3)
**Model Weights:**
- `artifacts/models/yolo11n.pt`: `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1`
- `artifacts/models/trained/teacher_yolo11n_E02.pt`: `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`

> **Production-readiness status:** **NOT declared production-ready.** Field accuracy on realistic multi-person classrooms has not yet met all proposed targets, and `392 / 420` Mass DOE annotation frames remain pending human verification.

## 1. Proposed Targets vs Achieved Values

| Metric | Proposed Target | Achieved (Current Production Default: V3) | Status |
| --- | ---: | ---: | --- |
| Teacher precision (`87` verified frames: `59` MIT B2 + `28` Mass DOE) | ≥ 98.0% | **96.30%** (`52/54`; `100.0%` on MIT B2, `88.24%` on Mass DOE) | **Below target** (`-1.70 pp`) |
| Teacher recall, strict (counting `unknown` on positive as miss) | ≥ 95.0% | **80.00%** (`52/65`; `88.10%` on MIT B2, `65.22%` on Mass DOE) | **Below target** (`-15.00 pp`) |
| Unknown duration on long recordings (`5 FPS`, MPS) | ≤ 5.0% | **29.32%** (`Nw4R3HwwiUY`), **29.67%** (`HyDTdzEc6mA`) | **Below target** |
| Arrival confirmation error (`MIT B2`, `gt=10.012 s`) | ≤ 5.0 s | **`+0.200 s`** (`10.212 s`) | **Met** (single video) |
| Scheduled report delivery (controlled scenarios) | 100% | **100%** (`43/43` targeted report/safety tests passed; live `Class Start Report` + exports HTTP `200`) | **Met** (controlled) |
| Existing regression suite | 0 regressions | **`303 passed, 10 subtests passed`** in full run + transient RTSP smoke `1 passed` on immediate rerun | **Met** |

## 2. Root-Cause Investigation of `track_association_rejected`

Direct frame-level diagnosis on `MIT B2` (`t=23.2–24.4`, `29.4–30.4`, `56.6–57.4`) and `Nw4R3HwwiUY` (`t=175.18–181.98`) revealed **two distinct mechanisms**:

1. **Unmatched E02 halo/torso duplicate boxes (`person_conf=0`):**
   - E02 emits a second wide halo (`MIT B2`, `containment(halo, person) = 0.996–1.000`, `IoU < 0.50`) or inner torso box (`Nw4R3HwwiUY`, `containment(person, torso) = 0.99`) with `person_conf=0` on the same single person.
   - `TrackManager` spawns a phantom ghost track, then marks the real teacher's `bt-1` / `bt-9` track `ambiguous=True` on subsequent frames (`physical_correspondence_unverified`).
2. **Genuine multi-person overlap & rapid panning (`Nw4R3HwwiUY`, `t=176.58–180.38`):**
   - `ndets=5–8` overlapping people with camera panning; `TrackManager` correctly rejects these as `ambiguous=True` (**valid safety rejection**).

## 3. Persistent Experiment Register

| ID | Timestamp | Change vs `2e35d5c` | Dataset / Split | Key Results | Decision / Reason | Artifact Path |
| --- | --- | --- | --- | --- | --- | --- |
| `v3_baseline` | 2026-12-19 | Frozen V3 (`suppress_unmatched_halos=False`) | `MIT B2` (`59` verified) | `TP=37, FP=0, unk_pos=5, unk_neg=17`, Prec `100.0%`, Strict Rec `88.10%`, F1 `93.67%`, Arrival err `+0.200 s` | **Retained default** | `private-data/audits/v4/mit_b2_v3_baseline.json` |
| `v3_baseline` | 2026-12-19 | Frozen V3 (`suppress_unmatched_halos=False`) | `Mass DOE` (`28` verified, `10 s` ctx) | `TP=15, FP=2, unk_pos=8, unk_neg=3`, Prec `88.24%`, Strict Rec `65.22%`, F1 `75.00%` | **Retained default** | `private-data/audits/v4/mass_doe_28_verified_comparison.json` |
| `v4_exp1` | 2026-12-19 | One-way halo suppression (`containment >= 0.80`) | `MIT B2` (`59` verified) | `TP=40, FP=0, unk_pos=2, unk_neg=17`, Prec `100.0%`, Strict Rec `95.24%`, F1 `97.56%` (`3/3` halo misses fixed) | Superseded by `v4_exp2` | `private-data/audits/v4/mit_b2_v4_halo_suppress.json` |
| `v4_exp1` | 2026-12-19 | One-way halo suppression | `Nw4R3HwwiUY` (`35.9 m`) | Unknown `631.60 s → 634.00 s` (`+2.40 s`), `track_association_rejected` `444.24 s → 446.65 s` | Inner torso duplicates missed | `private-data/audits/v4/Nw4R3HwwiUY_v4_halo_suppress.json` |
| `v4_exp2` | 2026-12-19 | Symmetric halo/torso suppression (`suppress_unmatched_halos=True`) | `MIT B2` (`59` verified) | `TP=40, FP=0, unk_pos=2, unk_neg=17`, Prec `100.0%`, Strict Rec `95.24%`, F1 `97.56%` | Single-person gain confirmed | `private-data/audits/v4/mit_b2_v4_sym_halo.json` |
| `v4_exp2` | 2026-12-19 | Symmetric halo/torso suppression | `HyDTdzEc6mA` (`27.7 m` holdout) | Supported `1,170.76 s → 1,198.28 s` (`+1.65 pp`), Unknown `493.87 s → 466.34 s` (`-27.53 s`), `track_association_rejected` `240.66 s → 221.05 s`, Episodes `242 → 208`, RSS `592.6 → 560.6 MB` | Coverage improved | `private-data/audits/v4/HyDTdzEc6mA_v4_sym_halo.json` |
| **`v4_exp2`** | 2026-12-19 | Symmetric halo/torso suppression | **`Mass DOE` (`28` verified, `10 s` ctx)** | `TP=15, FP=3, unk_pos=8, unk_neg=2`, Prec **`83.33%`** (**`-4.91 pp`** vs V3 `88.24%`), Strict Rec `65.22%`, F1 `73.17%` | **REJECTED AS DEFAULT** (`+1 FP`, `0 TP`); kept opt-in (`default=False`) | `private-data/audits/v4/mass_doe_28_verified_comparison.json` |

## 4. Genuine Blockers Requiring Human Input

1. **Human-verified ground truth:** `392 / 420` Mass DOE frames, `1 / 60` MIT B2 frame, and `2` college CCTV interval templates (`Day25_CamD_1`, `Mar31_CamD_1_Credits`) remain unreviewed.
2. **Host hardware ceiling:** MacBook Air M2 (`8 GB RAM`, `~7.3 / 8.2 GiB` host-wide swap) prevents sustained >2-camera concurrent MPS testing; campus-scale capacity is **not** claimed.

## 5. Mass DOE False-Positive Diagnosis

The extra V4 false positive is the human-verified absent frame `WJVd0RmibbM_0005` in `WJVd0RmibbM.mp4` at `183.934 s` (source frame `4410`). Its annotation has `teacher_boxes=[]` and `verified_absent=true`.

| Replay | Prediction at 183.934 s | Selected track | Physical continuity diagnostic |
| --- | --- | --- | --- |
| V3 baseline | `unknown`, `physical_correspondence_unverified` | `T0358` | `compatible_association=false`; not tracking-eligible |
| V4 Experiment 1 | `inferred`, `observed_track_role_retained` | `T0350` | `compatible_association=true`; tracking-eligible |
| V4 Experiment 2 | `inferred`, `observed_track_role_retained` | `T0346` | `compatible_association=true`; tracking-eligible |

Both V4 experiments selected the same low-confidence candidate (`teacher_confidence=0.3568`, below the `0.449` confirmation threshold; `person_confidence=0.9041`; association `0.8496`) with `role_confirmed=false`. A competing candidate had higher teacher confidence (`0.5273`), and the selected person box was unusually broad (`[37.06, 3.65, 563.78, 459.73]`). The V4 result therefore depended on retaining an unconfirmed role through an internally compatible track; that compatibility flag is not independent proof of a person identity.

The preceding trace identifies the trigger. At `182.891 s`, V3 retained a competing unmatched teacher candidate (`teacher_confidence=0.4547`) beside the selected lower-confidence candidate (`0.3467`). Both V4 modes recorded the stronger candidate as `unmatched_halo_suppressed` using containment against a person box; its associated match score was `0.579` and the assigned teacher candidate's confidence was only `0.130`. V3 later marked continuity incompatible, while both V4 modes retained tracking eligibility. Experiment 2 also suppressed additional inner candidates, but Experiment 1 produced the same false positive, so symmetric-only torso suppression is not required for the regression.

**Diagnosis:** suppression removed competing-candidate ambiguity, after which an unconfirmed teacher role was retained on the V4 primary track. The trace supports ambiguity loss plus role retention; it does not establish a ground-truth person-level identity swap. The target was tracked rather than reacquired, so incorrect reacquisition is not supported as the cause.

The complete 45-second per-sample traces are in `private-data/audits/v4/mass_doe_fp_diagnostics/WJVd0RmibbM_v3_baseline.json`, `WJVd0RmibbM_v4_exp1.json`, and `WJVd0RmibbM_v4_exp2.json`. The reviewed-frame comparison is `private-data/audits/v4/mass_doe_fp_diagnostics/WJVd0RmibbM_0005_side_by_side.png`.

## 6. V4 Experiment 3 — Evidence-Guarded Suppression

After identifying the failure mechanism, an opt-in `evidence_guarded` mode was added for controlled evaluation. Unlike Experiments 1 and 2, it suppresses an unmatched candidate only when:

- the containment rule identifies a duplicate;
- both the unmatched candidate and assigned teacher/person pair have physical association scores at or above the configured association threshold;
- the unmatched candidate is lower-confidence than the assigned teacher candidate; and
- the unmatched teacher candidate is not already marked ambiguous.

This preserves a stronger or ambiguous competing candidate instead of removing its evidence. Experiment 3 remains disabled by default (`suppress_unmatched_halos=False`); no production configuration changed. Unit tests cover the lower-confidence duplicate, stronger competing candidate, missing physical correspondence, and unchanged default.

Evaluation status and acceptance decision are recorded in the recovery addendum below after the controlled MIT B2 and Mass DOE replays. Additional independently reviewed classroom footage remains a required gate; model outputs are not human-verified labels.

## 7. Recovery Addendum — Experiment 3 Results

Experiment 3 was replayed sequentially at `5 FPS`/MPS over all `59` reviewed MIT B2 frames and all `28` reviewed Mass DOE frames. These are measurements on the existing reviewed splits, not independent validation.

| Dataset / experiment | TP | FP | Unknown on positive | Unknown on negative | Precision | Strict recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MIT B2 — V3 | 37 | 0 | 5 | 17 | 100.00% | 88.10% |
| MIT B2 — V4 Exp1 / Exp2 | 40 | 0 | 2 | 17 | 100.00% | 95.24% |
| MIT B2 — V4 Exp3 | 34 | 0 | 8 | 17 | 100.00% | 80.95% |
| Mass DOE — V3 | 15 | 2 | 8 | 3 | 88.24% | 65.22% |
| Mass DOE — V4 Exp2 | 15 | 3 | 8 | 2 | 83.33% | 65.22% |
| Mass DOE — V4 Exp3 | 15 | 2 | 8 | 3 | 88.24% | 65.22% |

The full Mass DOE Exp1 aggregate was not present in the recovered artifacts. On its five human-verified absent frames, Exp1 and Exp2 both produced three `present` predictions and two `unknown` predictions; V3 and Exp3 each produced two `present` and three `unknown`. Exp3 therefore removes the additional Mass DOE false positive relative to both prior suppression modes, but does not improve Mass DOE recall over V3.

Experiment 3 also **fails the maintained-recall gate**: on MIT B2 it loses three true positives relative to V3 and has three additional unknown-positive frames (`MIT18_06SC_110526_B2_300k_0025` through `_0027`). It fixes the WJV false positive by returning `unknown`, but that safety improvement is not enough to offset the measured recall regression. The combined reviewed-set strict recall is `49/65 = 75.38%`, versus V3 `52/65 = 80.00%`. **Experiment 3 is not accepted**; its mode remains experimental and disabled by default.

The MIT B2 and Mass DOE outputs are preserved under `private-data/audits/v4/mass_doe_fp_diagnostics/exp3_evidence_guarded/`. No human-verified classroom footage beyond the existing MIT B2 and Mass DOE frames is available, so identity-transfer behavior and generalization to fixed CCTV, civil-dress teachers, and other institutions remain unverified. Further tuning or acceptance requires additional independent human review.

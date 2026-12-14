# Accuracy, Decision Coverage & Split Audit Analysis

## Phase 1 Evaluation Audit Findings
1. **Ground-Truth Provenance:** MIT OCW positive frames were human-verified at the clip/interval level via contact-sheet inspection (excluding `0–6.5s` graphic intro title cards); bounding boxes for `evaluate()` on those verified intervals were derived from `yolo11n` person detections, not manually hand-drawn boxes.
2. **OUC-CGE Split Integrity Fixed:** `ouc_high_v1..v12` (`high_sample`) belonged to the same classroom session and had previously been split across dev and held-out. The leak-free evaluation moves ALL `ouc_high_*` clips into `development` (`11` clips) and reserves `ouc_low_*` (overhead camera), `mit_a2`, `mit_edu`, and `ev_8M_theta_flat` (`EVENT-CLASS`) for `held_out` (`9` clips).
3. **Title Cards Excluded from Classroom Denominators:** Graphic title cards (`0–6.5s`) were excluded from classroom accuracy denominators.
4. **140 Unresolved Observations Breakdown (Pre-Fix Held-Out):**
   - `83` (`59.3%`): `multiple_competing_candidates` (`62` in `mit_edu` seated interview, `21` in `ouc` student groups)
   - `25` (`17.9%`): `title_card_or_transition_with_residual_track_or_e02_noise`
   - `23` (`16.4%`): `candidate_accumulating`
   - `5` (`3.6%`): `non_teaching_person_outside_calibrated_seating_zone`
   - `3` (`2.1%`): `role_evidence_expired`
   - `1` (`0.7%`): `insufficient_temporal_evidence_or_track_fragmentation`

## Leak-Free Before-vs-After Results (`reports/leak_free_evaluation.json`, `reports/accuracy_vs_coverage.png`)
| Split | Config | Selective Acc | Decision Coverage | Accuracy (All Frames) | Role Precision | Role Recall | Role F1 | FTC | Unresolved |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Dev (11 clips)** | Exp A (`0.449`) | 0.5953 | 1.0000 | 0.5953 | 0.3835 | 1.0000 | 0.5544 | **172** | 0 |
| **Dev (11 clips)** | **Exp E (Selected)** | **0.9442** | **0.9694** | **0.9153** | **1.0000** | **0.8879** | **0.9406** | **0** | 13 |
| **Held-Out (9 clips)** | Exp A (`0.449`) | 0.9009 | 1.0000 | 0.9009 | 0.8635 | 1.0000 | 0.9267 | **34** | 0 |
| **Held-Out (9 clips)** | **Exp E (Selected)** | **0.8731** | **0.9417** | **0.8222** | **0.9827** | **0.7907** | **0.8763** | **3** | 20 |

## Task 1 Miss Diagnosis & Experiment G Comparison (`reports/experiment_g_comparison.json`)
- **Why Exp E missed teachers (`mit_a1`: 24, `mit_l1`: 12, `mit_a2`: 2, `mit_edu`: 43):** `61/81` misses (`75.3%`) were caused by `foot_y > 0.98` on waist-up/seated shots touching the bottom frame border (`mit_edu`: 36, `mit_l1`: 12, `mit_a1`: 11, `mit_a2`: 2); `13` were `E02` misses with residual track; `7` were genuine 2-person competition in `mit_edu`.
- **Exp G (Adaptive Hybrid) with `y <= 1.00` teaching zone:**
  - **Dev (`11` clips):** `P=1.0000, R=0.8879, F1=0.9406, SelAcc=1.0000, Cov=0.9153, FTC=0` (same as E on dev).
  - **Held-Out (`9` clips, previously inspected):** `P=0.9830, R=0.8047, F1=0.8849, SelAcc=0.9896, Cov=0.8397, FTC=3` (up from E's `R=0.7953, F1=0.8792`). Fresh independent adult lecture evaluation remains pending.

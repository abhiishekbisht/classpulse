# Hybrid Experiment Results & Production FPS Comparison

## Leak-Free Evaluation (`private-data/external-testing/reports/leak_free_evaluation.json`)
- **Dev (11 clips, `mit_a1`, `mit_l1`, `ouc_high_*`):**
  - **Exp A (`0.449`):** `SelAcc = 0.5953`, `Cov = 1.0000`, `FTC = 172`, `Precision = 0.3835`, `F1 = 0.5544`
  - **Exp E (Selected):** `SelAcc = 0.9442`, `Cov = 0.9694`, `AllAcc = 0.9153`, `FTC = 0`, `Precision = 1.0000`, `Recall = 0.8879`, `F1 = 0.9406`, `Unresolved = 13`
- **Held-Out (9 clips, `mit_a2`, `mit_edu`, `ev_8M_theta_flat`, `ouc_low_*`):**
  - **Exp A (`0.449`):** `SelAcc = 0.9009`, `Cov = 1.0000`, `FTC = 34`, `Precision = 0.8635`, `F1 = 0.9267`
  - **Exp E (Selected):** `SelAcc = 0.8731`, `Cov = 0.9417`, `AllAcc = 0.8222`, `FTC = 3`, `Precision = 0.9827`, `Recall = 0.7907`, `F1 = 0.8763`, `Unresolved = 20`

## Phase 7: Production FPS Comparison (`mit_a1.mp4`, 640px, Exp E, MPS)
Saved in `private-data/external-testing/reports/phase7_fps_comparison.json`:
| Setting | Selective Acc | Coverage | Unique Tracks | ID Switches | E2E Throughput (FPS) | Peak RSS |
|---|---:|---:|---:|---:|---:|---:|
| `640px @ 2 FPS` | 0.8842 | 0.8796 | 13 | 8 | 18.117 fps | 556.3 MB |
| **`640px @ 5 FPS` (`hybrid_e`)** | **0.9292** | **0.8856** | 12 | 8 | **32.778 fps** | 556.3 MB |
| `640px @ 10 FPS` | 0.9499 | 0.8854 | 11 | 7 | 30.699 fps | 556.3 MB |

Selected practical MacBook M2 production profile: **`hybrid_g` / `hybrid_e` (`640px @ 5.0 FPS`, `MPS`, single worker, `556.3 MB` RSS)**.

## Experiment G (Adaptive Hybrid) Summary (`reports/experiment_g_comparison.json`)
- **Features:** Confirmed-track spatial continuity outside `teaching_zone`, `0.35 / 0.22` confidence hysteresis, bounded `<= 2.0s` person-corroborated occlusion recovery for confirmed tracks, and explicit competing-candidate uncertainty.
- **Dev (`11` clips):** `P=1.0000, R=0.8879, F1=0.9406, FTC=0`
- **Held-Out (previously inspected `9` clips):** `P=0.9830, R=0.8047, F1=0.8849, SelAcc=0.9896, FTC=3` (vs E `R=0.7953, F1=0.8792`).

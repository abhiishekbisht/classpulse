# Hybrid Experiment Results (Experiments A–F on Real MPS Inference)

Raw predictions were generated once on Apple Silicon **MPS** (`teacher_yolo11n_E02.pt` + `yolo11n.pt`, `imgsz=640`, `nms_iou=0.70`, `2.0 FPS`) and cached by `(video_sha256, model_sha256, resolution, fps)` in `private-data/external-testing/reports/prediction_cache/`.

## Development Split Comparison (`10` clips, `384` frames)
Saved in `private-data/external-testing/reports/dev_experiments_a_f.json` and plotted in `private-data/external-testing/reports/experiment_comparison.png`:

| Experiment | Configuration | Selective Accuracy | Decision Coverage | Accuracy (All Frames) | False Teacher Confirmations | Unresolved |
|---|---|---:|---:|---:|---:|---:|
| **A** | `E02` teacher detector only (`0.449`) | 0.737 | 1.000 | 0.737 | **101** | 0 |
| **B** | `E02` + `yolo11n` person corroboration | 0.737 | 1.000 | 0.737 | **101** | 0 |
| **C** | Models + real `BYTETracker` | 0.802 | 0.578 | 0.464 | **44** | 162 |
| **D** | Models + tracking + spatial zones | 0.846 | 0.742 | 0.628 | **44** | 99 |
| **E** | Models + tracking + spatial & temporal | **0.937** | 0.703 | 0.659 | **17** | 114 |
| **F** | Experiment E + geometry posture cues | **0.937** | 0.703 | 0.659 | **17** | 114 |

## Untouched Held-Out Split (`9` clips, `374` frames)
Evaluated with frozen Experiment E configuration (`threshold=0.35`, `temporal_window=5.0s`, `role_threshold=0.65`, `minimum_dwell_seconds=0.0`) from `private-data/external-testing/reports/held_out_evaluation.json`:

| Configuration | Selective Accuracy | Decision Coverage | Accuracy (All Frames) | False Teacher Confirmations | Unresolved |
|---|---:|---:|---:|---:|---:|
| **A (`E02` Baseline `0.449`)** | 0.7353 | 1.0000 | 0.7353 | **99** | 0 |
| **Selected E (Frozen)** | **0.9915** | 0.6257 | 0.6203 | **2** | 140 |
| **F (+Posture, Frozen)** | **0.9915** | 0.6257 | 0.6203 | **2** | 140 |

**Key takeaway:** On unseen held-out classroom clips, the hybrid spatial + temporal pipeline reduced false teacher confirmations by **98.0%** (from **99** down to **2**) while achieving **99.15% selective accuracy** without retraining `E02`.

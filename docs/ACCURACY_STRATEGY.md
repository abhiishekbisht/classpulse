# Accuracy strategy

The principal risk is transfer from school scenes to adult classrooms. Uniforms, standing, and blackboard proximity can correlate with teacher labels without identifying a role. Validate on seated teachers, student presenters, civilian clothing, absent teachers, small boxes, occlusion and varied viewpoints. Record conditions independently of predictions.

Priority order: (1) obtain independently reviewed, room-disjoint college footage and negatives, (2) tune operating points on validation recordings and compare lecture-level errors, (3) test tracking and temporal context on the same sessions, (4) assess resolution and targeted, reviewed hard negatives, (5) consider secondary verification only when it improves held-out outcomes within latency and memory limits. These are proposals; their accuracy gains are unmeasured.

The source preparation report records 8,426 positive train images and 2,999 positive validation images, and excludes 555 and 239 unverified negative images respectively. Recording independence remains unknown. E01's recorded final smoke epoch has precision 76.381%, recall 72.068%, mAP50 77.643% and mAP50–95 47.686%. E02's epoch-six values are precision 84.93%, recall 81.604%, mAP50 87.714%, mAP50–95 61.229%. These are validation measurements on the existing dataset, and E02 values are interim.

## Hybrid Ablation Ladder (Experiments A–F)

Per faculty guidance, evaluate existing weights (`E02` + `yolo11n`) with computer vision, tracking, and classroom rules **before** collecting new datasets or retraining (`ml/hybrid_experiments.py`):

| Experiment | Configuration | Primary Question |
|---|---|---|
| **A** | `E02` teacher detector only | Raw detector baseline & false teacher confirmations |
| **B** | `E02` + `yolo11n` person association | Whether generic person fusion stabilizes missed/partial boxes |
| **C** | Models + real `BYTETracker` | Track continuity (`tracking_continuity`) and flicker reduction |
| **D** | Models + tracking + spatial calibration | Suppressing seated/student false positives outside `teaching_zones` |
| **E** | Models + tracking + spatial & temporal rules | Arrival-time error, presence-duration error, and unresolved case rate |
| **F** | Experiment E + `PostureEstimator` | Whether upright/gesture cues improve held-out F1 within M2 8 GiB limits |

All splits must separate development and held-out test recordings, track `selective_accuracy`, `decision_coverage`, and `correct_over_all_frames`, and never treat uncalibrated rule weights as probabilities.

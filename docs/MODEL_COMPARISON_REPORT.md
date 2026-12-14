# Model Comparison Report

## Evaluated Checkpoints (No Retraining or Extra Downloads)
1. **E02 Teacher Candidate Detector (`artifacts/models/trained/teacher_yolo11n_E02.pt`, 5.2 MB):**
   - Runs natively on Apple Silicon `mps` (`13.1–42.7 ms` at `640px`).
   - High recall on front-of-room blackboard instructors (`mit_a1`, `mit_l1`, `mit_a2`), but fires on **101/384** dev frames and **99/374** held-out frames in student-only group classrooms (`OUC-CGE`) when used alone (Experiment A).
2. **YOLO11n Pretrained Person Detector (`artifacts/models/yolo11n.pt`, 5.4 MB, AGPL-3.0):**
   - Runs natively on Apple Silicon `mps` (`13.0–18.4 ms` at `640px`).
   - Reliable person localization across front, corner, and overhead classroom angles (`100%` person frame coverage on `OUC-CGE` clips), enabling person-corroborated tracking and spatial zone filtering when paired with `E02` + `BYTETracker`.
3. **Optional Pose Model:** Deferred; Experiment F (lightweight geometry posture cues) matched Experiment E on held-out metrics (`99.15%` selective accuracy, `FTC = 2`), so downloading an additional pose checkpoint was unnecessary for M2 `8 GB` memory efficiency.

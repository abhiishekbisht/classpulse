# ClassPulse 1.0.0 — Model Card & Evaluation Status

## 1. Active Production Models
- **Teacher Candidate Detector (`E02`):** `artifacts/models/trained/teacher_yolo11n_E02.pt` (SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`). YOLO11n-based single-class detector (`640px`, candidate threshold `0.10`, role threshold `0.35`, NMS IoU `0.70`, `mps`).
- **Person Detector:** `artifacts/models/yolo11n.pt` (Ultralytics pretrained COCO person class `0`, `640px`, threshold `0.25`, `mps`).
- **Tracking & Role Intelligence:** `UltralyticsByteTrackAdapter` + `TrackManager` + `TeacherIntelligence` (`configs/role_intelligence_profiles.json` `hybrid_g`).

## 2. Measured Runtime Performance (MacBook M2, 8 GB, `mps`)
- **Live / Webcam Hybrid G (`640px`, `5 FPS`):** `32.90–64.12 ms` mean inference latency, `553.6–613.4 MB` peak RSS.
- **Controlled Real-Neural Lecture Lifecycle (`60` frames from `mit_a1.mp4` + background):** `0.0s` arrival error, `0.0166` presence-ratio error, `10.79 ms` report finalization (`private-data/external-testing/reports/phase40_neural_validation.json`, `phase41_neural_lifecycle.json`).

## 3. Licensing & Provenance
- Ultralytics YOLO11 code and pretrained weights declare **AGPL-3.0**. Private local execution is permitted; public distribution requires choosing a compliant license route.
- Evaluation open-license footage: `MIT OCW 18.06SC` (`CC BY-NC-SA 4.0`) and `OUC-CGE` (`OSF Open-Access Non-Commercial Research`). Restricted institutional footage remains blocked via SHA-256 denylist.

## 4. Independent Evaluation Status & Limitations
- **Not Independently Evaluated:** Independent human-reviewed bounding-box, track-ID, and lecture-event ground truth on unseen institutional classroom recordings is unavailable (`private-data/external-testing/annotations/` contains no human-reviewed labels).
- Historical open-corpus aggregates (`experiment_g_comparison.json`: `1.0` dev precision / `0.8879` recall / `0.9406` F1; `0.9830` / `0.8047` / `0.8849` on former held-out split) are preserved for reference only and are **not** fresh independent accuracy claims.
- Use `ml/prepare_unseen_annotation_template.py` and `ml/accuracy.py` to record independent human labels before reporting field precision, recall, F1, or mAP@50.

The G3 temporal correction uses the registered checkpoints without retraining. The detector output, physical-track support, and accumulated role evidence remain separately represented. The matched Day25 and Mar31 replays evaluate temporal behavior and report consistency. Field accuracy remains unmeasured. See [Temporal Presence Stability](TEMPORAL_PRESENCE_STABILITY_REPORT.md).

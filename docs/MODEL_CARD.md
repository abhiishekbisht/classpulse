# E02 teacher detector

E02 is a compact YOLO11n teacher-box detector intended for local inference with human review. A raw detection confidence describes a candidate box. The shared monitoring pipeline uses separate evidence for teacher role, doorway events and presence duration.

The highest recorded SCB5 validation epoch is 30. Its precision is 0.94759, recall 0.93666, mAP50 0.96891 and mAP50–95 0.78328. The E02 standard F1 plot marks 0.449 as the confidence at peak rounded F1 of 0.94. The operating-point matrix contains 2,820 matched boxes, 156 unmatched predictions and 191 misses. Its PR plot reports filtered mAP50 of 0.919. A supplied filtered mAP50–95 of 0.745 lacks an archived numeric result for verification.

The run CSV includes repeated epochs 18 through 22. Epoch 22 also appears after epoch 30. The E02 export and the current training best checkpoint have different byte digests. No saved evaluation manifest binds the plotted validation run to an exact checkpoint hash. The research catalog records the export digest for future integrity checks.

The prepared splits contain positive images only. Cross-recording independence, false alarms on teacher-absent lectures, college presenter confusion, seated-teacher recall, event accuracy and device latency remain unverified. See the [experiment notebooks](../notebooks/README.md) for reconstruction, checksums and independent evaluation procedures.

## Recovered provisional registry version

Registry version teacher_yolo11n_E02_recovered_v1 points to artifacts/models/trained/teacher_yolo11n_E02.pt (SHA-256 2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515). The production loader verified the single teacher class and completed a blank synthetic-image MPS smoke test. Provisional settings are confidence 0.449, NMS IoU 0.7, image size 640 and preferred device MPS. Standard results are reproduced SCB5 validation values. Operating-point TP is derived from the 3,011 instance count and 191 misses, conditional on that count applying to the operating evaluation. Latency was unavailable. Historical byte identity and college-domain performance are unverified.


## M3.4 licensing and local-runtime update · 8 December 2026

Ultralytics YOLO11 code and default pretrained YOLO11 weights declare AGPL-3.0. E02 was initialized from YOLO11n and is assessed under the same default license route pending a written alternative. AGPL does not prohibit private local execution; distribution and modified network-accessible use have additional source and notice duties. This project contains no root license declaration. The owner must choose a compliant distribution/deployment route before release. Dataset and underlying footage rights are separate. See [MODEL_LICENSE_AUDIT.md](MODEL_LICENSE_AUDIT.md).

M3.4 reconfirmed E02 SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515`. Local YOLO11n COCO asset `yolo11n.pt` matched a fresh byte-for-byte retrieval from the configured official Ultralytics v8.3.0 release URL; the publisher does not provide a checksum in the project manifest, so the local SHA is not represented as a publisher checksum. Actual `LocalDetector` initialization verified the person class ID 0. Five warm-ups followed by 30 measured sequential E02 + generic-person MPS calls used only generated blank 640×640 images; neither model detected a person, as expected. Per-model and combined timings and limitations are in `docs/BUILD_LOG.md`. No checkpoint was edited.

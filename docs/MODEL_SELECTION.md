# Pretrained-first model selection

- OMRtraining teacher/student YOLO11n listing reports mAP@50 98.3%, precision 93%, recall 97.3%, but references a 70-image model-version dataset. Publisher results, not our results. Listing license CC BY 4.0 for dataset; separate checkpoint export and use terms must be verified. https://universe.roboflow.com/omrtraining/student_teacher_detection
- SCB5 dataset YAML lists guide, answer, On-stage interaction, blackboard-writing, teacher, stand, screen, blackBoard. Teacher is directly relevant; do not map stand or other behaviors to teacher or student by default. Source archive ~1.66 GB; license and original footage permissions need checking. https://huggingface.co/datasets/wintonYF/SCB-Dataset/tree/main/SCB5_Teacher_Behavior_Stand_BlackBoard_Sreen_20250406
- SCB subsets overlap; do not concatenate without provenance and duplicate checks. https://github.com/Whiffe/SCB-dataset
- TBU supplies temporal behavior labels, not equivalent teacher bounding boxes. https://github.com/cai-KU/TBU
- ClassVision ACAR is a workflow reference, not an automatically usable dataset; exclude identity recognition. https://github.com/Pranay-Rokade/ClassVision-ACAR

## Experimental gate

Compare original specialized checkpoint versus teacher-only SCB checkpoint versus fine-tuned YOLO11n/s on permitted datasets. For teacher-only training, ensure every visible teacher is labeled; retain valid explicit empty labels. For two-class training, both role labels must be exhaustive or use separate tasks. Audit partial annotations and source-specific label semantics; never simply rename a behavior as student/teacher. Split by source recording/classroom before augmentation, eliminate near-duplicates, and keep a separate untouched test set. A secondary generic person detector may supply candidates but not prove role. Test temporal association and conditional secondary inference as separate ablations; require measured improvement before adding complexity. Measure teacher precision/recall/F1, mAP50/mAP50-95, negative-frame accuracy, start/end errors and status accuracy, event false positives/misses/delay, presence ratio error, and latency/memory on M2. Do not equate detector confidence with accuracy. No results yet.

## December sprint

Keep E02 provisional until frozen weights are tested on recording-disjoint adult classrooms. Compare E01 and E02 at the same operating point, including teacher-absent rooms and student presentations. Measure false starts and missed arrivals as well as detector precision/recall.

## Accuracy scorecard

Use identical externally reviewed recordings and per-condition results for each candidate. Record training-source overlap, model checksum, class semantics and frozen validation-selected threshold. Choose based on false and missed lecture reports, presence-ratio error, coverage, detector metrics and resource use, with the competition category weights as guidance. No tournament winner has been selected.


## M3.4 pretrained model and license decision · 8 December 2026

Keep registered E02 as the teacher detector. Keep local YOLO11n as an opt-in generic person proposal/association model only; it supplies no teacher identity evidence and its confidence is not fused. Both actual models initialized and ran sequentially on MPS using blank synthetic input. YOLO11s adds no demonstrated capability and remains unused. Do not use the SCB5 YOLOv7 checkpoint until both checkpoint and dataset rights plus its original runtime are resolved.

No additional neural model is selected. YOLOX-Nano is the only conditional future candidate if an authorized group-disjoint ablation establishes a need for an independent lightweight person proposal model and its exact checkpoint/data rights are confirmed. YOLO-World and OWL-ViT add open-vocabulary boxes, not validated teacher-role evidence; their added terms, dependencies and compute are not justified without reviewed footage. See [MODEL_LICENSE_AUDIT.md](MODEL_LICENSE_AUDIT.md).

## M3.5 provisional release-candidate selection · 8 December 2026

Keep registered `teacher_yolo11n_E02_recovered_v1` with SHA-256 `2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515` and the current tracked production baseline: candidate floor 0.10, teacher threshold 0.449, 640 pixels, NMS 0.70, 2 FPS, baseline tracking and contextual role. The distinct detector-only reference remains .449/640/.70. No new default is selected from the synthetic ablation.

The 21-case fixture ablation found that temporal profiles abstained more but did not remove the three student-only false confirmations; optional person association and behavior diagnostics did not change role outcomes. Retain temporal profiles as experimental, person association as optional/experimental, behavior as diagnostic-only and disabled normally, and conditional verification as deferred/unintegrated. See `artifacts/research/M3.5/ablation_report.md` and its machine-readable JSON for per-scenario denominators and timing.

The original “No results yet” note above describes the earlier pre-M3.5 selection gate. M3.5 adds synthetic software experiment results, not independent college accuracy. Event and time-weighted presence metrics are unavailable without independently annotated lecture truth. AGPL project distribution/network terms, SCB5 rights, and authorized footage remain separate unresolved readiness gates. The 8 GB M2 application headroom and real dual-model cadence trade-off remain unverified.

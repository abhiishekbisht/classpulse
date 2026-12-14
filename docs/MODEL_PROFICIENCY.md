# Model proficiency — Studio 3.2

## Independent evaluation status

**Not independently evaluated.** The eligible local corpus is described in `private-data/external-testing/manifests/video_inventory.csv` and `sources.json`. MIT OCW and OUC clips have existing recorded permission for non-commercial model evaluation and annotated demonstrations. No new video or dataset was downloaded.

The current `external-testing/annotations/` directory contains only thumbnail PNGs. There are no timestamped independent bounding-box labels, exhaustiveness declarations, annotator identities/review records, anonymous ground-truth track IDs, or independently verified role labels. Predicted boxes in `reports/prediction_cache*` are model outputs and are not ground truth.

| Requested metric | Current independently measured result |
|---|---|
| Precision / recall / F1 | Not independently evaluated |
| mAP@50 | Not independently evaluated; independent bounding boxes unavailable |
| False teacher confirmations | Not independently evaluated |
| False negatives | Not independently evaluated |
| Decision coverage / unresolved observations | Available as descriptive session outputs; correctness is not established |
| Tracking fragmentation | Not independently evaluated; ground-truth track continuity unavailable |

Historical `experiment_g_comparison.json` reports development G precision 1.0, recall 0.8879 and F1 0.9406; the already-inspected former held-out split reports 0.9830 / 0.8047 / 0.8849. These are preserved historical aggregates, **not validated fresh accuracy measurements**. Their underlying independent annotation provenance is not recoverable from the current annotations directory. The held-out clips have influenced prior optimization and must not be described as a fresh held-out test.

## Actual inference coverage

The Studio 3.2 efficiency run uses the existing approved MIT development clip and records actual timestamped observations, device, candidate detections, tracks, and processing measurements. It validates execution, not detection accuracy. Unknown or ambiguous role observations remain unknown; lack of a detection does not establish confirmed teacher absence. Anonymous track identifiers do not identify a named teacher.

## Engine audit

The inherited uploaded-video monitor used E02 `LocalDetector`, `Fusion` with its optional person detector disabled, and the repository's baseline `TrackManager`. Ultralytics ByteTrack exists as a separate adapter and the YOLO11n weights exist, but their presence on disk does not prove they participated in an uploaded-video run. Studio 3.2 now explicitly integrates the existing person detector and ByteTrack adapter into the recorded-video monitor. The final benchmark JSON records both actual detectors and Ultralytics ByteTrack plus TrackManager; the initial teacher-only benchmark was superseded. Model weights and production thresholds have not been modified by benchmarking.

# Reproducing the ClassPulse detector experiments

Open the four notebooks in order from the project root or the notebooks directory. Use a Python 3.11+ analysis kernel with Jupyter, pandas, Matplotlib, Pillow and PyYAML. The default path reads local artifacts and requires neither PyTorch nor a model load. The optional ML paths use the dependencies in requirements-ml.txt. The E02 package snapshot is in artifacts/evaluation/E02_metadata/environment.txt. Keep the training environment separate from notebook tooling.

| Notebook | Engineering question |
|---|---|
| [01 · Data preparation and EDA](01_Data_Preparation_EDA.ipynb) | Which source labels survived preparation, how many distinct boxes remain, and what leakage checks are missing? |
| [02 · Model training](02_Model_Training.ipynb) | What settings and weights can be recovered from each run, and which parts of the E02 history are ambiguous? |
| [03 · Model evaluation](03_Model_Evaluation.ipynb) | How do standard validation and confidence-filtered results differ, and what evidence supports each metric? |
| [04 · Inference and validation](04_Inference_and_Validation.ipynb) | How does a trusted registered export enter the application, and what independent measurements are still needed? |

## Restore the inputs

The research catalog in configs/research/experiments.json points to the original run folders, frozen export paths and byte digests. E01 lives under runs/detect/artifacts/training/teacher_nano_smoke. E02 lives under artifacts/training/E02_yolo11n_full. Restore the original args.yaml, results.csv, best and last checkpoints, exported models and evaluation figures at those paths. The data notebook also uses the authorized local SCB5 preparation tree under private-data and its preparation report. Keep institutional inputs and prediction mosaics local.

Run All evaluates each notebook independently. Saved outputs document retrospective analysis. RUN_FULL_AUDIT requires a verified group manifest and reads all images. RUN_TRAINING starts a new experiment only after explicit activation. RUN_IMAGE_INFERENCE, RUN_VIDEO_INFERENCE and RUN_BENCHMARK require an approved input, AUTHORIZED_INPUT and a selected registry record. The video CLI writes normal application session and report records. Check lecture duration and room calibration before enabling it.

## Reproduce and extend

1. Review the preparation report, split provenance and dataset paths. On a different machine create a local copy of the dataset YAML with its path pointing to the restored images and labels. Use that copy in the launch options. Preserve the historical YAML.
2. In notebook 02 choose the E01 or E02 template and a fresh run ID. Review the generated CLI and Python options. The E02 fresh-start initializer is reconstructed. The saved E02 args describe a resume. Exact terminal history is unavailable.
3. The opt-in Python launcher reserves a new artifact directory and saves launch options, package versions, seed, preparation/configuration digests and run status. Ultralytics supplies args.yaml, results.csv and weights. Preserve every original row. Give resumed processes distinct attempt records and record the parent checkpoint digest. Avoid concurrent writers to a run directory.
4. Store the validation command, confidence and IoU settings, evaluation split manifest, exact evaluated checkpoint digest and numeric results beside the plots. Keep standard validation and operating-point reports in separate folders. Record unresolved annotation and domain limitations.
5. Add the run and trusted export digest to training_runs in configs/research/experiments.json. Register a deployment version only after checking provenance and label semantics, using classpulse.registry and the post-training runbook. A catalog entry alone does not activate a model.

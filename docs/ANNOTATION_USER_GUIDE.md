# ClassPulse Annotation & Temporal Evaluation Guide

This guide explains how to review and confirm genuine teacher-role ground truth using the localhost annotation tool, and how to run the reproducible temporal evaluation pipeline once human review is complete.

## 1. Launch the Localhost Annotator

Run from the repository root. The review queue opens on the first fully pending Mass DOE recording by default:

```bash
.venv/bin/python -m ml.annotate_unseen --port 8765
```

Then open in your browser:

```
http://127.0.0.1:8765
```

> **Note:** The annotator binds strictly to `127.0.0.1` so private classroom recordings and manifests are never exposed externally.

---

## 2. Recommended Priority Order

Use the **Manifest** dropdown in the top bar to switch between recordings:

1. **Massachusetts DOE** (`mass_doe_pending_review/*_annotation_template.json`):
   - Prioritize its `14` recordings (`392` frames pending) for non-MIT classroom diversity. Sample and triage across recordings before spending the review budget deeply on one clip.
   - Tag civil-dress teachers, occlusion, competing candidates, students-only/teacher-absent cases, and role uncertainty when visually supported.
2. **Fixed-view CCTV and panoramic classrooms**:
   - The authorized inventory includes `24` OUC-CGE fixed-view recordings and `2` panoramic Event Class recordings, but no frame manifests currently cover them. Prepare new templates before using this tool to review them; do not treat their absence from the queue as reviewed.
3. **MIT B2** (`unseen_pending_review/MIT18_06SC_110526_B2_300k_annotation_template.json`):
   - `59/60` frames already reviewed; `1` frame remains.
4. **College CCTV temporal templates** (`Day25_CamD_1`, `Mar31_CamD_1_Credits`):
   - Review interval ground truth only after their source videos are restored; both source files are currently unavailable in the workspace.

The manifest selector groups recordings by collection and shows reviewed/pending counts. Use **Review queue** to work through unclassified frames or existing tags such as occlusion, students-only, civil-dress teacher, competing candidates, and role uncertainty. **Next Unreviewed** wraps within the selected recording and queue. **Save Triage Tags (keep pending)** records human-supplied review categories and notes without changing label fields or marking a frame reviewed. Current pending Mass DOE and MIT frames have no scenario tags, so treat them as requiring human triage; do not infer labels from model output.

---

## 3. Annotating Temporal Intervals (Full Videos)

When a manifest includes a source video (`Day25_CamD_1`, `Mar31_CamD_1_Credits`):

1. **Play / Seek**: Use the HTML5 video player, `-0.2s` / `+0.2s` step buttons, and `0.5x` / `1x` / `2x` speed buttons (or keyboard: `Space` = play/pause, `←` / `→` = ±0.5s).
2. **Mark Entry & Exit**: Press **Mark Entry (Now)** (`E`) when the actual lecturer visibly enters, and **Mark Exit (Now)** (`X`) when the lecturer visibly leaves.
3. **Add Intervals**:
   - Set **Start (s)** and **End (s)** (or click **Now** next to each field).
   - Choose the interval category:
     - **+ Present** (`teacher_present`)
     - **+ Absent** (`teacher_absent`)
     - **+ Outside** (`temporarily_outside`)
     - **+ Occluded** (`teacher_occluded`)
     - **+ Uncertain** (`role_uncertain`)
     - **+ Missing Footage** (`missing_footage`)
   - Intervals autosave immediately (`PUT /api/temporal-intervals`). Overlapping or out-of-bounds intervals are rejected automatically.
4. **Confirm Human Review**:
   - Check **Already present at start** / **Still present at end** if applicable.
   - Only check **Human Verified (ready for eval)** once you have finished reviewing the recording, then click **Save Temporal GT**.

---

## 4. Annotating Bounding Boxes (Frame Manifests)

When a manifest contains extracted frames (e.g., Mass DOE `30` frames per video):

1. Click and drag on the canvas to draw a bounding box around the **teacher only** (do not box students or bystanders).
2. Optionally check scenario tags (`seated`, `occlusion`, `students_only`, `standing_students`) and add notes.
3. Click:
   - **Mark Teacher Present (save boxes)** if the teacher is visible.
   - **Mark Verified Teacher Absent** if no teacher is present.
   - **Mark Uncertain** if the teacher's identity cannot be reliably determined.
4. Use **Next Unreviewed** to advance to the next pending frame.

---

## 5. Run Reproducible Temporal Evaluation

Once you have marked one or more temporal manifests as **Human Verified**, run:

```bash
.venv/bin/python -m ml.evaluate_temporal \
  --annotations private-data/external-testing/annotations \
  --outputs private-data/outputs
```

Unreviewed manifests (`reviewed: false`) are automatically skipped and listed under `pending_paths` so unverified predictions are never reported as ground-truth accuracy.

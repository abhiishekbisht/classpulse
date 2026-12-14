# ClassPulse 4.3 — Evaluator Viva Preparation

1. **Why use Hybrid G (E02 + YOLO11n + ByteTrack + Spatial/Temporal Rules) instead of training a larger custom model?**
   - Our MacBook M2 (`8 GB` unified memory) constraint and limited institutional labels favor combining the existing fine-tuned `E02` teacher candidate detector with pretrained `YOLO11n` person detection, `ByteTrack`, calibrated `Teaching Zone` / `Entrance Zone` polygons, and temporal hysteresis—cutting false teacher confirmations while keeping latency at `33–64 ms` on `mps`.

2. **How do you prevent a student standing near the board or a brief occlusion from triggering false attendance judgments?**
   - Detector confidence (`90/70` colour bands) is kept strictly separate from confirmed teaching role. Temporal continuity (`TeacherIntelligence`) + spatial calibration (`CameraCalibration`) filter transient candidates, brief occlusions (`< 3s` doorway / `< 10s` healthy) accumulate into `uncertain_seconds` rather than `departure`, and `assigned_faculty` is explicitly marked as timetable metadata rather than model-verified identity.

3. **How does ClassPulse distinguish camera failure (`no_data`) from teacher absence?**
   - Stream interruptions or unreadable frames emit `camera_no_data` and accumulate `no_data_seconds`, which adds to `presence_ratio_upper` (`[present / D, (present + uncertain + no_data + unobserved) / D]`). `no_data` never triggers `unattended_cutoff`, `departure`, or any `ExceptionReport`.

4. **What happens if a teacher arrives 20 minutes late or leaves early and returns?**
   - After `15 minutes` (`900s`) with healthy camera coverage and no confirmed arrival, `unattended_cutoff` is emitted; if the teacher arrives at `20 minutes`, `unattended_cutoff` is preserved and `subsequent_arrival` is recorded (`late_arrival_after_cutoff`). If a teacher leaves early (`> 300s` before scheduled end) and returns, `early_departure:1` is updated in place with `return_at` rather than creating duplicate reports.

5. **How are RTSP camera credentials protected?**
   - `sanitize_stream_url()` strips embedded `user:pass` (`rtsp://***@host:port/path`) before storing in PostgreSQL or returning in APIs/reports. Scheduled monitoring resolves `camera_credential_ref` in memory from local environment variables or `private-data/runtime/camera_credentials.json`.

6. **What is the current independent accuracy status?**
   - Controlled pipeline execution, policy boundaries, and `mps` latency are verified, but independent human-annotated ground truth on unseen institutional classrooms is not yet available (`docs/MODEL_PROFICIENCY.md`). No fabricated accuracy is claimed; an annotation template workflow (`ml/prepare_unseen_annotation_template.py` + `ml/accuracy.py`) is ready for human reviewers.

# Original guide requirement checklist

Source of truth: `ClassPulse - Detailed Problem and Requirements.pdf` (Gulzar Group of Institutions, supplied in `/Users/datalynx/Downloads`). The guide describes an eventual scheduled CCTV system. This checklist records the current Studio product; Phase 3.3 adds local webcam detection and Phase 3.4 adds live RTSP stream detection (`rtsp://...`).

| Guide requirement | Studio status | Evidence or gap |
|---|---|---|
| Teacher-specific classroom detection, not every person as teacher | Partial | E02, YOLO11n, Hybrid G and ByteTrack run on video and webcam. Webcam roles remain unreviewed candidates without classroom calibration or identity proof. |
| Per-frame teacher present YES/NO, detector confidence percent and 90/70 colour bands | Partial | Detections, confidence and anonymous IDs exist. Webcam reports uncertainty; Studio does not claim a verified teacher YES/NO or implement the guide's exact confidence bands. |
| Accept video or folder of extracted frames | Partial | Uploaded videos validate, preview and analyze; frame-folder import is missing. |
| Live feed in real time and changing on-screen class status | Partial | Live RTSP stream ingestion (`classpulse/live_feed.py`), webcam, and progressive uploaded-video inference run locally with Hybrid G + ByteTrack. Classrooms, normalized zone calibration, and timetable occurrences are persisted in PostgreSQL; scheduled punctuality rules remain pending. |
| Timetable-based start status: on time ≤5 min, late >5–15 min, absent after 15 min with reliable coverage | Implemented in Phase 3.6 | `LecturePunctualityEngine` (`classpulse/punctuality.py`) + `Policy` (`grace=300s`, `attendance_deadline=900s`) track `first_observed_at`, `role_confirmed_at`, `subsequent_arrival_at`, `no_data`, and `uncertain_role` with idempotent PostgreSQL `lecture_events`. |
| End status: departure before last five minutes, return tracking | Implemented in Phase 3.7 | `LecturePunctualityEngine` detects doorway-supported departures/returns (`departure:N`, `return:N` via `event_key`), classifies `ended_early` (`>300s` before scheduled end), and excludes `no_data`/occlusion from confirmed departure. |
| Total teacher-present minutes, class-period ratio and 75% decision | Implemented in Phase 3.7 | Cumulative `present_seconds`, `absent_seconds`, `uncertain_seconds`, `no_data_seconds`, `[presence_ratio, presence_ratio_upper]`, and `criterion_75_status` (`YES`/`NO`/`PENDING / UNCERTAIN`) are persisted in PostgreSQL, shown in Studio, and included in reports. |
| Class Start and Early End reports emitted when events are confirmed | Missing from active Studio | Studio generates video/webcam analysis reports only. |
| No-data distinct from not attended | Implemented in analysis semantics | Webcam disconnect and invalid footage do not assert teacher absence; uncertainty remains explicit. |
| Robustness to lighting, view angle, occlusion, sitting and movement | Not independently demonstrated | Requires controlled, labelled unseen classroom evaluation. |
| Unseen-set precision, recall, F1, mAP@0.5 and mAP@0.5:0.95; presence, punctuality and report accuracy | Missing independent evidence | `docs/MODEL_PROFICIENCY.md` identifies unavailable independent labels. No fabricated score is reported. |
| Reproducible code, requirements, training configuration and run instructions | Partial | Source, configs, requirements and runbooks exist; clean-machine and model provenance audit remain. |
| Deliverables: dataset splits, final weights, evaluation report, demo video and technical documentation | Partial | Weights and documentation exist. Authorised dataset submission, independent evaluation and final demo video remain. |

Phase 3.3 webcam and Phase 3.4 live RTSP sessions save timestamped detections and PDF/CSV/JSON report metadata in PostgreSQL (with embedded stream credentials redacted). Streams are processed locally in memory and are not automatically recorded. A webcam or uncalibrated stream view alone cannot establish teacher identity, timetable status, or punctuality.

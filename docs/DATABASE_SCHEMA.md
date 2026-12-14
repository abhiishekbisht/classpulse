# ClassPulse 1.0.0 — PostgreSQL Schema

ClassPulse uses PostgreSQL 17 via SQLAlchemy 2.x, Psycopg 3, and Alembic migrations `0001`–`0005`. All timestamps are timezone-aware (`UTC`); media bytes stay on disk under `private-data/`.

| Table | Purpose | Key Constraints & Indexes |
|---|---|---|
| `recordings` | Uploaded/imported recording metadata, SHA-256, decoder validation | UUID PK; unique `storage_path`; `checksum_sha256` index |
| `analysis_sessions` | Session lifecycle, optional `recording_id`/`classroom_id`/`lecture_occurrence_id`, `recording_offset_seconds`, latest JSONB snapshot | UUID PK; FKs (`SET NULL`); `lifecycle_status` index |
| `observations` | Sampled frame detections, confidence, role state, camera health | Bigint PK; `analysis_session_id` `CASCADE`; unique `(analysis_session_id, source_frame_index)` |
| `analysis_outputs` | Annotated MP4 and session report artifacts | UUID PK; `analysis_session_id` `CASCADE` |
| `classrooms` | `room_code`, `department`, `camera_label`, sanitized `camera_stream_url`, `camera_credential_ref`, `calibration_json` | UUID PK; unique `room_code` |
| `timetable_schedules` | Dated and recurring weekly lecture schedules | UUID PK; `classroom_id` `CASCADE` |
| `lecture_occurrences` | Timezone-aware lecture instances, punctuality timestamps, `present/absent/uncertain/no_data` seconds, `presence_ratio` bounds, `criterion_75_status` | UUID PK; `classroom_id` `CASCADE`; `occurrence_date` index |
| `lecture_events` | Idempotent lifecycle events (`lecture_started`, `first_observation`, `role_confirmed`, `on_time_start`, `late_start`, `unattended_cutoff`, `subsequent_arrival`, `departure:N`, `return:N`, `early_end`, `camera_no_data`, `lecture_ended`) | UUID PK; `lecture_occurrence_id` `CASCADE`; unique `(lecture_occurrence_id, event_key)` |
| `exception_reports` | Auto-generated and human-reviewed exception reports (`late_start`, `unattended_lecture`, `early_departure`, `below_75_presence`) | UUID PK; `lecture_occurrence_id` `CASCADE`; unique `(lecture_occurrence_id, report_key)` |

## Migrations
Run `.venv/bin/alembic upgrade head` after pulling schema changes. Automated tests use a separate database whose name ends in `_test` (e.g. `CLASSPULSE_DB_NAME=classpulse_test`).

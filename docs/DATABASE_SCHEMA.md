# PostgreSQL Schema

ClassPulse Studio uses PostgreSQL through SQLAlchemy 2.x and Psycopg 3. Alembic revision `0001` creates the initial schema. Timestamps are timezone-aware; source-video seconds remain independent floating-point media offsets. Media bytes are kept on disk.

| Table | Purpose | Main constraints and indexes |
|---|---|---|
| `recordings` | Original filename, safe storage path, SHA-256, size, decoder metadata, validation status, and creation time | UUID PK; unique path; nonnegative size; checksum index |
| `analysis_sessions` | Optional recording FK, source type, lifecycle, model profile, progress, start/completion/error, and latest snapshot | UUID PK; recording `SET NULL`; lifecycle and recording indexes |
| `observations` | Sampled source frame/time, anonymous local track ID, bounding box, confidence, role state, heuristic evidence, and detections | Bigint PK; session `CASCADE`; unique `(analysis_session_id, source_frame_index)`; source-time and elapsed-time indexes |
| `analysis_outputs` | Annotated MP4 path, size, checksum, and creation time | UUID PK; session `CASCADE`; nonnegative size; session index |

## Deletion behavior

Deleting a session cascades only its observations and output metadata. It does not remove video files. Deleting a recording row sets the session’s nullable recording reference to null. No historical rows are copied from SQLite.

## Empty database expectation

A fresh install contains the Alembic version row and zero application rows in all four domain tables. QA writes use a separately named `*_test` database.

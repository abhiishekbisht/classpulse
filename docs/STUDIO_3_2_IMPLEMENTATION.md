# ClassPulse Studio 3.2

Studio 3.2 extends the existing single video workspace with progressive backend inference previews, live/fast modes, session recovery, and focused video analysis reports. No timetable or named identity is required.

## Initial inspection

The initial working tree was clean at commit 5e591bf. The actual port 8000 health endpoint confirmed PostgreSQL connected and selected E02/MPS/Hybrid G. Alembic revision 0001 and the four domain tables existed, each initially empty. No data reset is performed in this phase.

The old browser tab showed a WhatsApp upload rejected because its checksum is in the preserved pre-reset restricted list. This is distinct from ordinary permitted local footage, which already uses a confirmation and can validate. Restrictions remain enforced. Frontend errors must identify rejected footage rather than claim a connection failure.

The reference VisionTrack repository was inspected for the continuous annotated-video interaction. Its vehicle metrics and code are not used as ClassPulse evaluation evidence.

See PROGRESSIVE_INFERENCE_ARCHITECTURE.md, VIDEO_ANALYSIS_REPORT.md, MODEL_PROFICIENCY.md, MODEL_EFFICIENCY.md and STUDIO_3_2_QA.md for contracts and measured limits.

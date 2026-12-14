# Progressive inference architecture

One heavy inference thread owns the selected recording. Source frames are decoded sequentially, detected, tracked, and passed through role intelligence. The session publishes the same decoded packet and its associated detections to a bounded preview channel. SSE delivers timestamped JPEG results to the existing Studio video stage. The browser does not draw these detections over an independently advancing original player.

The live mode uses source timestamps to pace preview where hardware permits; fast mode proceeds at hardware speed. Preview sampling, neural sampling and processing throughput are separate measurements. Dropping a superseded preview is independent of PostgreSQL observation batching. Browser disconnection must not cancel durable analysis. Stop is session scoped; no unsafe pause/resume is provided.

Videos, JPEG evidence, reports and exports remain on local disk. Existing JSONB session snapshots retain performance metadata and analysis_outputs retains paths, checksums and sizes. The existing schema can represent these outputs without destructive migrations or new binary storage.

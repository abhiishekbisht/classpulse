# ClassPulse — evaluator walkthrough

This guide matches the **current Jinja2/vanilla-JS application**, not the retired webcam-oriented Studio layout.

## Prerequisites

- Follow [SETUP.md](SETUP.md) to prepare Python, PostgreSQL, FFmpeg, administrator credentials, and the two authorized model checkpoints.
- Use a tested, intact, legally authorized recording for the demo; avoid the known corrupt `01.mp4` as a full-duration example.
- For scheduled report examples, provision a linked lecture occurrence and validated fixture evidence. Do not present a standalone upload as a scheduled Class Start Report.
- Keep experimental halo suppression and 3-second occlusion settings disabled unless separately verified.

## Local startup

```sh
.venv/bin/alembic upgrade head
CLASSPULSE_EVALUATION_MODE=0 CLASSPULSE_DEV_HTTP_COOKIES=1 \
  .venv/bin/uvicorn classpulse.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Open <http://127.0.0.1:8000/login> and sign in. The application opens on **Studio** at <http://127.0.0.1:8000/studio>.

## Demonstration sequence

1. **Studio** (`/studio`): Upload or reopen a saved authorized video. Show independent processing progress and playback time, source-timestamped role evidence, a teacher-presence timeline, and annotated MP4 export. Make clear that `Unknown` and `No Data` do not mean absence.
2. **Classrooms** (`/classrooms`): Show a registered classroom, approved camera assignment, and calibrated zones. Explain that viewpoint and occlusions affect role confidence.
3. **Timetable** (`/timetable`): Show a dated or recurring lecture and the configured punctuality/absence policy. A scheduled occurrence is required for lecture-level decisions.
4. **Reports** (`/reports`): The tab order is **Video Summaries → Class Start Reports → Early End Reports → All Exceptions → Lecture History**. Open an existing summary and download supported exports. For a linked scheduled fixture, open Class Start/Early End examples and explain provisional versus final status.
5. **Persistence**: Reload the page and reopen the saved session/report. A corrupted video should remain visibly incomplete, not incorrectly show 100% valid observations.
6. **Admin settings**: If authorized as a super-admin, show account administration and storage controls via the profile menu; do not display credentials, OTP seeds, private disk paths, or confidential footage.

## Optional live camera fixture

On a machine with MediaMTX and FFmpeg installed, use an authorized local clip and follow [SETUP.md](SETUP.md) for loopback RTSP. Verify the stream and camera configuration before the demonstration. Do **not** imply the laptop benchmark proves multi-camera institutional capacity.

## Evaluator questions

**How does it distinguish a teacher without a uniform?** It combines learned teacher-role candidates with general person detections, tracking, calibrated classroom context and temporal evidence. This is an estimate, not verified identity.

**What if the teacher leaves the frame?** A short compatible track gap may be supported; an unverified gap is uncertain. Absence requires defensible evidence, not merely a blank board.

**What if teacher confirmation is late?** Earlier appearance can be credited only if the same physical track is supported; no arbitrary grace time is added to detected arrival.

**What if decoding fails?** ClassPulse preserves the partial analysis and identifies incomplete monitoring; the source must be repaired or replaced.

**Does cloning work on any laptop?** Not automatically: PostgreSQL, FFmpeg, Python, checkpoints and environment setup are required. Apple Silicon was the primary tested host; cross-platform performance is not fully validated.

See [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md), [SUBMISSION_PLAYBACK_AUDIT.md](SUBMISSION_PLAYBACK_AUDIT.md), and [MODEL_CARD.md](MODEL_CARD.md) for the boundary between measured behavior and open field-validation work.

# External Video Validation & Scenario Coverage

All 19 selected clips (10 `development`, 9 `held_out`) were normalized via FFmpeg to `libx264`, `yuv420p`, `scale='min(1280,iw)':-2`, `-an`, `-movflags +faststart`, and verified with `ffprobe` + `cv2.VideoCapture` decoding and frame-seeking.

## Development vs. Held-Out Split (No Same-Recording Leakage)
- **Development (10 clips, 384 sampled frames @ 2.0 FPS):** `mit_a1`, `mit_l1`, `ouc_high_v1`, `ouc_high_v2`, `ouc_high_v5`, `ouc_high_v7`, `ouc_high_v9`, `ouc_low_v1`, `ouc_low_v3`, `ouc_low_v6`.
- **Held-Out (9 clips, 374 sampled frames @ 2.0 FPS):** `mit_edu`, `mit_a2`, `ouc_high_v3`, `ouc_high_v4`, `ouc_high_v8`, `ouc_high_v11`, `ouc_low_v2`, `ouc_low_v5`, `ouc_low_v10`.

## Observed Scenario Coverage (`TC01`–`TC20`)
- **Covered & Observed:**
  - `TC01` (Teacher standing near blackboard): `mit_a1`, `mit_l1`, `mit_a2`
  - `TC02` (Teacher writing/explaining at board): `mit_a1`, `mit_l1`, `mit_a2`
  - `TC03` (Teacher moving across front): `mit_l1`
  - `TC04` (Teacher sitting while teaching): `mit_edu` (Prof. Gilbert Strang seated)
  - `TC06` (Students present without teacher): all 14 `ouc_high_*` / `ouc_low_*` clips + MIT title cards
  - `TC08` (Multiple standing people): `ouc_high_v1`, `ouc_high_v4`, `ouc_high_v5`
  - `TC09` (Two plausible candidates near board): `mit_edu`
  - `TC10` (Partial occlusion): `ouc_high_*`, `ouc_low_*`
  - `TC14` (Dark/poor lighting fade): `mit_a1`, `mit_a2`
  - `TC16` (Different camera angles): front blackboard vs corner high-angle vs overhead hexagonal table
  - `TC17` (Crowded classroom): `ouc_high_*`, `ouc_low_*`
  - `TC19` (Person standing in room without teaching): `ouc_high_v1`, `ouc_high_v4`, `ouc_high_v5`, `ouc_low_v1`, `ouc_low_v2`
- **Missing in Downloaded Corpus:** `TC05`, `TC07`, `TC11`, `TC12`, `TC13`, `TC15`, `TC18`, `TC20` (marked missing rather than invented; policy arrival/departure/gap tests verified via controlled `Policy`/`Lecture` fixtures).

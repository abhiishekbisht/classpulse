# Five-minute ClassPulse demonstration

Start the local application from the project root with `.venv/bin/python -m uvicorn classpulse.server:app --host 127.0.0.1 --port 8000`. Open `http://127.0.0.1:8000/guide`, also linked from Live monitoring. Each selection feeds scripted boxes and timestamps through the same session, tracker, doorway observer, policy and SQLite revision service used by the monitor. The guide uses a temporary ledger per replay. Use Live monitoring to retain a scripted session for later review and export.

| Time | Operator action and point to explain |
|---|---|
| 0:00–0:40 | Open the doorway scenario. Explain the decision the college needs to review: when a teacher was first verifiably in the room, how long coverage supports presence, and which reports need human review. Identify the scripted source label. |
| 0:40–1:30 | Use Next checkpoint to reach role confirmation. The first candidate appears at 0 s, crosses the doorway at 1 s and earns role confirmation at 2 s. Read the observed and confirmed times beside the frame reference. |
| 1:30–2:15 | Step through the exit at 6 s and return at 9 s. Expand Early End Report, first before the return and then after it. The second revision adds the return while preserving the departure. |
| 2:15–3:05 | Play to the end at 300×. Show the 3,285 seconds of missing coverage and the uncertain final criterion. The clock advances between checkpoints. Coverage and decisions show the last published sample. |
| 3:05–4:10 | Select Absent first fifteen minutes. Step to the preliminary report at 10:00 and the start decision at 15:00. The scenario explicitly supplies reviewed empty frames. In real monitoring a missed detection alone supplies insufficient evidence for this verdict. Play to the final summary. |
| 4:10–5:00 | Select Exactly 75 percent and advance to the final summary. Explain the inclusive threshold. Open Model performance on the guide and identify the validation split, interim epoch and outstanding college evaluation. |

## Technical viva

- **Why YOLO11n?** E02 investigates a compact teacher-box detector on constrained hardware. Model selection still requires a frozen-checkpoint comparison at matched operating points and measured device latency.
- **How are training labels prepared?** The SCB5 preparation retains the teacher class. Missing annotations need review before a frame can serve as a negative. Recording and classroom groups must be separated before augmentation. Adult presenters and seated teachers are independent test cases for school-to-college transfer.
- **How does a box become a role?** The shared path associates candidate boxes across frames by overlap. It combines detector evidence with room context across multiple timestamps. Tied candidates can leave the role unresolved. The optional ByteTrack bridge awaits real-backend validation.
- **How is arrival dated?** Directional crossing and dwell establish a doorway event. The ledger stores source time, confirmation time and a frame reference. A sighting inside a calibrated classroom can support an on-time decision even without a visible crossing. Anonymous track IDs apply within the session.
- **How is attendance calculated?** Confirmed present seconds divided by the full scheduled duration give the lower bound. Inferred, unknown, no-data and remaining lecture time contribute to the possible upper bound. The decision stays uncertain when those bounds straddle 75%.
- **How are reports reviewed?** Start and early-departure reports keep event and generation times. On the main dashboard the operator can inspect JSON history, save a review and export it. A final summary includes interval totals. The guide presents the revisions available at each checkpoint.
- **What does a score establish?** A frame confidence is the detector's raw output. SCB5 precision, recall and mAP describe validation boxes. The E01 epoch 3 and E02 epoch 6 figures shown on screen were checked against their training CSV rows. Independent evaluation needs teacher boxes, timestamped events and lecture totals from held-out college recordings.
- **What happens when evidence fails?** A camera gap contributes no-data time. Competing roles require fresh evidence. A fragmented return needs a short, unopposed motion link, fresh role confirmation and a measured entry. A genuine return can remain unresolved when any of these is missing. The demonstration cannot determine field accuracy, operator latency or identity-switch frequency.

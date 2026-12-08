# M4 synthetic lecture policy evaluation

Execution: pure synthetic policy and report replay; no detector, checkpoint, GPU, footage or training

Cases: 10; punctuality classifications correct: 10/10.
Arrival timestamp MAE: 0.0 s (n=8).
Departure timestamp MAE: 0 s (n=2); return timestamp MAE: 0 s (n=1).
Presence duration MAE: 0.0 s; presence ratio MAE: 0.0 percentage points.
Start reports produced: 9/10; duplicate start reports: 0; arrival-report publication-delay MAE: 1.0 s (n=7).
No-arrival reports are triggered at the deadline; camera no-data correctly has no start classification report.
Total unknown/no-data seconds across scenarios: 150.0 (descriptive sum, scenarios overlap in time).

| Scenario | Expected start status | Actual | Present seconds | Presence ratio | Start report |
|---|---|---|---:|---:|---|
| full_attendance | Started on time | Started on time | 100 | 1.000 | yes |
| grace_boundary | Started on time | Started on time | 90 | 0.900 | yes |
| late_boundary | Late start | Late start | 70 | 0.700 | yes |
| after_deadline | Not attended | Not attended | 69 | 0.690 | yes |
| never_arrived | Not attended | Not attended | 0 | 0.000 | yes |
| camera_failure | Needs review / no data | Needs review / no data | 0 | 0.000 | no |
| exact_threshold | Started on time | Started on time | 75 | 0.750 | yes |
| unknown_tail | Started on time | Started on time | 50 | 0.500 | yes |
| early_departure_return | Started on time | Started on time | 90 | 0.900 | yes |
| end_boundary_departure | Started on time | Started on time | 90 | 0.900 | yes |

These scores measure policy/reporting arithmetic conditional on hand-authored observation intervals. They do not measure upstream detection, role identity, doorway perception, real-world accuracy, or the correctness of the supplied judging brief. The integrated detector scenarios remain qualitative existing tests and are reported separately.

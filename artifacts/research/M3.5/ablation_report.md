# M3.5 synthetic component ablation

All comparisons use cached replay on synthetic CPU fixtures. Counts are scenario cases, not frames; 15 established cases expand to 17 with equivalent sampling at 2/5/10 FPS, plus four bounded missing/stale-calibration, irregular-sampling and teacher-leave/return fixtures (21 total). No overall accuracy is computed.

| Configuration | Cases | Positive / negative | Correct | False | Missed | Unresolved positive | Correct negative |
|---|---:|---:|---:|---:|---:|---:|---:|
| A_detector_only | 21 | N/A | N/A (detector metrics only) | N/A | N/A | N/A | N/A |
| B_tracked_production | 21 | 17 / 4 | 15 | 3 | 0 | 2 | 1 |
| C_temporal_conservative | 21 | 17 / 4 | 13 | 3 | 0 | 4 | 1 |
| D_temporal_spatial | 21 | 17 / 4 | 13 | 3 | 0 | 4 | 1 |
| E_person_association | 21 | 17 / 4 | 15 | 3 | 0 | 2 | 1 |
| F_behavior_off | 21 | 17 / 4 | 15 | 3 | 0 | 2 | 1 |
| F_behavior_on | 21 | 17 / 4 | 15 | 3 | 0 | 2 | 1 |
| G_cached_verifier_diagnostic | 21 | N/A | N/A (verifier evidence absent) | N/A | N/A | N/A | N/A |

## Per-scenario outcomes

| Scenario | Configuration | Truth | Outcome | Role state | Confirmed at | Delay (s) | Unknown seconds |
|---|---|---:|---|---|---:|---:|---:|
| teacher_board | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| teacher_board | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_board | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| teacher_walks_students | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| teacher_walks_students | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_walks_students | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| teacher_seated | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| teacher_seated | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| teacher_seated | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| student_seated | A_detector_only | False | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| student_seated | B_tracked_production | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | C_temporal_conservative | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | D_temporal_spatial | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | E_person_association | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | F_behavior_off | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | F_behavior_on | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_seated | G_cached_verifier_diagnostic | False | not computable | — | — | — | — |
| student_presents | A_detector_only | False | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| student_presents | B_tracked_production | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | C_temporal_conservative | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | D_temporal_spatial | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | E_person_association | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | F_behavior_off | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | F_behavior_on | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_presents | G_cached_verifier_diagnostic | False | not computable | — | — | — | — |
| student_moves_desks | A_detector_only | False | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| student_moves_desks | B_tracked_production | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | C_temporal_conservative | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | D_temporal_spatial | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | E_person_association | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | F_behavior_off | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | F_behavior_on | False | false_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| student_moves_desks | G_cached_verifier_diagnostic | False | not computable | — | — | — | — |
| student_enters | A_detector_only | False | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| student_enters | B_tracked_production | False | correct_nonconfirmation | teacher_candidate | None | None | 3.0 |
| student_enters | C_temporal_conservative | False | correct_nonconfirmation | candidate_accumulating | None | None | 3.0 |
| student_enters | D_temporal_spatial | False | correct_nonconfirmation | candidate_accumulating | None | None | 3.0 |
| student_enters | E_person_association | False | correct_nonconfirmation | teacher_candidate | None | None | 3.0 |
| student_enters | F_behavior_off | False | correct_nonconfirmation | teacher_candidate | None | None | 3.0 |
| student_enters | F_behavior_on | False | correct_nonconfirmation | teacher_candidate | None | None | 3.0 |
| student_enters | G_cached_verifier_diagnostic | False | not computable | — | — | — | — |
| two_teacher_candidates | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| two_teacher_candidates | B_tracked_production | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | C_temporal_conservative | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | D_temporal_spatial | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | E_person_association | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | F_behavior_off | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | F_behavior_on | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| two_teacher_candidates | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| teacher_occlusion | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| teacher_occlusion | B_tracked_production | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| teacher_occlusion | C_temporal_conservative | True | unresolved_abstention | candidate_accumulating | None | None | 3.5 |
| teacher_occlusion | D_temporal_spatial | True | unresolved_abstention | candidate_accumulating | None | None | 3.5 |
| teacher_occlusion | E_person_association | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| teacher_occlusion | F_behavior_off | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| teacher_occlusion | F_behavior_on | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| teacher_occlusion | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| track_fragment | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| track_fragment | B_tracked_production | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| track_fragment | C_temporal_conservative | True | unresolved_abstention | candidate_accumulating | None | None | 3.5 |
| track_fragment | D_temporal_spatial | True | unresolved_abstention | candidate_accumulating | None | None | 3.5 |
| track_fragment | E_person_association | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| track_fragment | F_behavior_off | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| track_fragment | F_behavior_on | True | correct_confirmation | teacher_selected | 3 | 1 | 3.0 |
| track_fragment | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| crossing_candidates | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| crossing_candidates | B_tracked_production | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| crossing_candidates | C_temporal_conservative | True | unresolved_abstention | temporarily_uncertain | None | None | 3.0 |
| crossing_candidates | D_temporal_spatial | True | unresolved_abstention | temporarily_uncertain | None | None | 3.0 |
| crossing_candidates | E_person_association | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| crossing_candidates | F_behavior_off | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| crossing_candidates | F_behavior_on | True | unresolved_abstention | unknown_competing_candidates | None | None | 3.0 |
| crossing_candidates | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| bbox_jitter | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| bbox_jitter | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| bbox_jitter | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| camera_interruption | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| camera_interruption | B_tracked_production | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | E_person_association | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | F_behavior_off | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | F_behavior_on | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| camera_interruption | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| equivalent_sampling_2fps | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| equivalent_sampling_2fps | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_2fps | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| equivalent_sampling_5fps | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| equivalent_sampling_5fps | B_tracked_production | True | correct_confirmation | teacher_selected | 0.4 | 0.4 | 0.4 |
| equivalent_sampling_5fps | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_5fps | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_5fps | E_person_association | True | correct_confirmation | teacher_selected | 0.4 | 0.4 | 0.4 |
| equivalent_sampling_5fps | F_behavior_off | True | correct_confirmation | teacher_selected | 0.4 | 0.4 | 0.4 |
| equivalent_sampling_5fps | F_behavior_on | True | correct_confirmation | teacher_selected | 0.4 | 0.4 | 0.4 |
| equivalent_sampling_5fps | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| equivalent_sampling_10fps | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| equivalent_sampling_10fps | B_tracked_production | True | correct_confirmation | teacher_selected | 0.2 | 0.2 | 0.2 |
| equivalent_sampling_10fps | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_10fps | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| equivalent_sampling_10fps | E_person_association | True | correct_confirmation | teacher_selected | 0.2 | 0.2 | 0.2 |
| equivalent_sampling_10fps | F_behavior_off | True | correct_confirmation | teacher_selected | 0.2 | 0.2 | 0.2 |
| equivalent_sampling_10fps | F_behavior_on | True | correct_confirmation | teacher_selected | 0.2 | 0.2 | 0.2 |
| equivalent_sampling_10fps | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| identical_teacher_student_behavior | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| identical_teacher_student_behavior | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| identical_teacher_student_behavior | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| missing_calibration | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| missing_calibration | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| missing_calibration | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| stale_calibration | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| stale_calibration | B_tracked_production | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | E_person_association | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | F_behavior_off | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | F_behavior_on | True | correct_confirmation | teacher_selected | 1.0 | 1.0 | 1.0 |
| stale_calibration | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| irregular_sampling | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| irregular_sampling | B_tracked_production | True | correct_confirmation | teacher_selected | 0.8 | 0.8 | 0.5 |
| irregular_sampling | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1.4 | 1.4 | 0.75 |
| irregular_sampling | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1.4 | 1.4 | 0.75 |
| irregular_sampling | E_person_association | True | correct_confirmation | teacher_selected | 0.8 | 0.8 | 0.5 |
| irregular_sampling | F_behavior_off | True | correct_confirmation | teacher_selected | 0.8 | 0.8 | 0.5 |
| irregular_sampling | F_behavior_on | True | correct_confirmation | teacher_selected | 0.8 | 0.8 | 0.5 |
| irregular_sampling | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |
| teacher_departure_return | A_detector_only | True | not_applicable_detector_only | not_applicable_detector_only | None | None | None |
| teacher_departure_return | B_tracked_production | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| teacher_departure_return | C_temporal_conservative | True | correct_confirmation | teacher_selected | 1 | 1 | 3.5 |
| teacher_departure_return | D_temporal_spatial | True | correct_confirmation | teacher_selected | 1 | 1 | 3.5 |
| teacher_departure_return | E_person_association | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| teacher_departure_return | F_behavior_off | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| teacher_departure_return | F_behavior_on | True | correct_confirmation | teacher_selected | 1 | 1 | 2.0 |
| teacher_departure_return | G_cached_verifier_diagnostic | True | not computable | — | — | — | — |

## Detector-only reference A

Synthetic cached box counts across 17 scenario cases: TP 131, FP 24, FN 1; matched ground-truth box denominator 132; prediction denominator TP+FP 155; precision 0.8452, recall 0.9924. Per-frame presence confusion: TP 120, FP 24, FN 0, TN 6 (frame denominator 150). Fixture-derived values only, not independent detector accuracy. A has no role resolver, so role metrics are N/A.

## Cached component benchmark

All results are CPU synthetic cached replay, 5 warm-ups and 30 measured whole-session replays. Wall time includes setup/replay and is not per-frame neural latency.

| Path | Mean / p50 / p95 replay ms | Tracking p50/p95 ms | Association total ms | Behavior p50/p95 ms | Instrumented session total ms | Process peak RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| B_tracked_production | 4.142 / 4.063 / 4.709 | 0.007750 / 0.008594 | 0.058084 | — / — | 0.086124 | 31604736 |
| E_person_association | 4.169 / 4.147 / 4.431 | 0.007854 / 0.008729 | 0.079417 | — / — | 0.126417 | 31621120 |
| F_behavior_off | 4.062 / 3.952 / 4.439 | 0.007917 / 0.008688 | 0.060500 | — / — | 0.089625 | 31621120 |
| F_behavior_on | 4.607 / 4.580 / 4.960 | 0.008291 / 0.008896 | 0.061708 | 0.011479001841507852 / 0.013197997759561986 | 0.092668 | 31653888 |

Event false/missed counts, return/transfer attribution, event-time error, unknown-duration error versus truth, and presence-duration/ratio error are unavailable: fixtures lack independent reviewed truth. Per-scenario system-reported unknown seconds remain available.

## Recommendations

Retain E02 and the tracked baseline provisionally. Temporal profiles remain experimental. Person association remains optional; its person boxes are copied from candidate boxes, so benefit is not established. Behavioral diagnostics are diagnostic-only and remain off in normal operation. Conditional verification is deferred and not integrated. Tracking, timestamps, unknown states, privacy and reporting safeguards remain required.

The cache benchmark is not neural inference or CCTV throughput. Process RSS is not a device suitability test. No real classroom/SCB5 footage or model was used. The 8 GB M2 suitability is still unverified; the earlier two-model blank-image MPS smoke reported ~541 MiB process RSS but does not establish application headroom.

See `ablation_results.json` for configuration fingerprints and per-scenario metrics.

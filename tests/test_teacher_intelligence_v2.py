"""Unit tests for Teacher Intelligence V2, Calibration V2, and selective crop mapping."""
import numpy as np

from classpulse.calibration import CameraCalibration
from classpulse.detectors import Frame, Prediction, selective_crop_predict
from classpulse.intelligence import CandidateEvidence, RoleIntelligenceConfig, TeacherIntelligence


def test_adaptive_v2_persistent_tracking_and_decay():
    cfg = RoleIntelligenceConfig(
        mode="adaptive_v2",
        window_seconds=8.0,
        minimum_confidence=0.45,
        confirmation_observations=2,
        evidence_bin_seconds=0.5,
        freshness_seconds=3.0,
        release_score=0.22,
        role_continuity_hold_seconds=2.5,
        continuity_decay_per_second=0.06,
        retention_confidence_floor=0.22,
    )
    intel = TeacherIntelligence(config=cfg)

    # 1. Accumulate and confirm primary teacher track t1
    d1 = intel.update(0.0, [CandidateEvidence("t1", 0.0, 0.86, teaching_zone=True, role_hint=1.0)])
    assert d1.status == "candidate_accumulating"
    d2 = intel.update(0.6, [CandidateEvidence("t1", 0.6, 0.84, teaching_zone=True, role_hint=1.0)])
    assert d2.status == "teacher_selected"
    assert d2.track_id == "t1"

    # 2. Brief detector confidence dip (0.28, turning away / seated) retains t1 without dropping
    d3 = intel.update(1.2, [CandidateEvidence("t1", 1.2, 0.28, teaching_zone=False, role_hint=1.0, previously_confirmed=True)])
    assert d3.status == "teacher_selected"
    assert d3.track_id == "t1"

    # 3. Brief 1-frame detector miss within hold window retains t1 via controlled decay
    d4 = intel.update(2.0, [])
    assert d4.status == "teacher_selected"
    assert d4.track_id == "t1"
    assert d4.reason == "role_continuity_hold"

    # 4. After hold window expires, role expires cleanly (not held indefinitely)
    d5 = intel.update(6.5, [])
    assert d5.track_id is None
    assert d5.status in {"role_evidence_expired", "temporarily_uncertain"}


def test_adaptive_v2_operator_assisted_flag():
    cfg = RoleIntelligenceConfig(mode="adaptive_v2", minimum_confidence=0.45)
    intel = TeacherIntelligence(config=cfg)
    intel.confirm_operator_track("t_op", 1.0)
    dec = intel.update(1.0, [CandidateEvidence("t_op", 1.0, 0.40, teaching_zone=True)])
    assert dec.status == "teacher_selected"
    assert dec.track_id == "t_op"
    assert dec.operator_assisted is True


def test_calibration_board_ignore_and_crop():
    cal = CameraCalibration.from_dict({
        "schema_version": 2,
        "camera_id": "cam-101",
        "calibration_id": "cal-101",
        "teaching_zone": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.6], [0.1, 0.6]],
        "board_area": [[0.15, 0.08], [0.55, 0.08], [0.55, 0.35], [0.15, 0.35]],
        "ignore_regions": [[[0.8, 0.8], [0.98, 0.8], [0.98, 0.98], [0.8, 0.98]]],
        "overlaps": [["board_area", "teaching_zone"]],
    })
    assert cal.in_board_area((0.3, 0.2))
    assert cal.in_ignore_region((0.9, 0.9))
    crop = cal.teaching_crop_region()
    assert crop is not None
    assert crop[0] <= 0.1 and crop[2] >= 0.6


def test_selective_crop_coordinate_mapping():
    class _StubDetector:
        def predict(self, frame):
            # Return a box in crop coordinates [10, 20, 50, 80]
            return [Prediction(frame.identifier, frame.timestamp, (10.0, 20.0, 50.0, 80.0), "stub", "1.0", "teacher", 0.88, "stub")]

    img = np.zeros((400, 800, 3), dtype=np.uint8)
    frm = Frame(1, 0.5, img)
    preds = selective_crop_predict(_StubDetector(), frm, (0.25, 0.25, 0.75, 0.75))
    assert len(preds) == 1
    # Crop origin is (200, 100), so mapped box must be (210, 120, 250, 180)
    assert preds[0].box == (210.0, 120.0, 250.0, 180.0)

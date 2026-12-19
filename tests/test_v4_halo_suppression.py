"""Safety tests for opt-in one-way and symmetric unmatched-halo suppression."""

from __future__ import annotations

import numpy as np

from classpulse.detectors import Frame, Prediction
from classpulse.fusion import Fusion


class _StubDetector:
    def __init__(self, rows: list[Prediction]) -> None:
        self._rows = rows

    def predict(self, frame: Frame) -> list[Prediction]:
        return list(self._rows)

    def close(self) -> None:
        pass


def _pred(box: tuple[float, float, float, float], conf: float, label: str = "teacher") -> Prediction:
    return Prediction(
        frame_id=1,
        timestamp=1.0,
        box=box,
        model="stub",
        version="v1",
        label=label,
        confidence=conf,
        provenance="test",
    )


def _frame() -> Frame:
    return Frame(identifier=1, timestamp=1.0, image=np.zeros((360, 480, 3), dtype=np.uint8), source_pts_seconds=1.0)


def test_suppresses_wide_unmatched_halo_around_single_person() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.45, "teacher")
    teacher_halo = _pred((294.0, 106.0, 480.0, 360.0), 0.80, "teacher")
    person_real = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_halo]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
    )
    out = fusion.predict(_frame())
    assert len(out) == 1
    assert out[0].teacher.box == teacher_real.box
    assert out[0].person is not None
    suppression = next(e for e in fusion.evidence if e.state == "unmatched_halo_suppressed")
    assert suppression.teacher is not None
    assert suppression.teacher.box == teacher_halo.box


def test_one_way_suppression_only_removes_outer_halo_candidates() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.45, "teacher")
    teacher_halo = _pred((294.0, 106.0, 480.0, 360.0), 0.80, "teacher")
    person_real = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    halo_fusion = Fusion(
        _StubDetector([teacher_real, teacher_halo]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
        halo_suppression_mode="one_way",
    )
    assert len(halo_fusion.predict(_frame())) == 1

    teacher_real = _pred((290.0, 61.0, 490.0, 462.0), 0.71, "teacher")
    teacher_torso = _pred((291.0, 62.0, 486.0, 229.0), 0.42, "teacher")
    person_real = _pred((290.0, 61.0, 490.0, 462.0), 0.91, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_torso]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
        halo_suppression_mode="one_way",
    )
    out = fusion.predict(_frame())
    assert len(out) == 2


def test_suppresses_inner_unmatched_torso_duplicate_inside_single_person() -> None:
    teacher_real = _pred((290.0, 61.0, 490.0, 462.0), 0.71, "teacher")
    teacher_torso = _pred((291.0, 62.0, 486.0, 229.0), 0.42, "teacher")
    person_real = _pred((290.0, 61.0, 490.0, 462.0), 0.91, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_torso]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
    )
    out = fusion.predict(_frame())
    assert len(out) == 1
    assert out[0].teacher.box == teacher_real.box


def test_does_not_suppress_when_second_person_is_present() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.45, "teacher")
    teacher_wide = _pred((294.0, 106.0, 480.0, 360.0), 0.80, "teacher")
    person_1 = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    person_2 = _pred((400.0, 115.0, 470.0, 355.0), 0.85, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_wide]),
        _StubDetector([person_1, person_2]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
    )
    out = fusion.predict(_frame())
    assert len(out) == 2


def test_evidence_guarded_suppression_requires_weaker_candidate_and_correspondence() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.80, "teacher")
    teacher_halo = _pred((294.0, 106.0, 480.0, 360.0), 0.40, "teacher")
    person_real = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_halo]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
        halo_suppression_mode="evidence_guarded",
    )
    out = fusion.predict(_frame())
    assert len(out) == 1
    suppression = next(e for e in fusion.evidence if e.state == "unmatched_halo_suppressed")
    assert suppression.teacher is not None
    assert suppression.teacher.box == teacher_halo.box


def test_evidence_guarded_preserves_stronger_unmatched_competing_candidate() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.45, "teacher")
    teacher_candidate = _pred((294.0, 106.0, 480.0, 360.0), 0.80, "teacher")
    person_real = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_candidate]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
        halo_suppression_mode="evidence_guarded",
    )
    assert len(fusion.predict(_frame())) == 2
    assert not any(e.state == "unmatched_halo_suppressed" for e in fusion.evidence)


def test_evidence_guarded_preserves_candidate_without_physical_association() -> None:
    teacher_real = _pred((200.0, 160.0, 220.0, 260.0), 0.80, "teacher")
    teacher_unmatched = _pred((0.0, 0.0, 480.0, 360.0), 0.30, "teacher")
    person_real = _pred((200.0, 160.0, 220.0, 260.0), 0.90, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_unmatched]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
        suppress_unmatched_halos=True,
        halo_suppression_mode="evidence_guarded",
    )
    assert len(fusion.predict(_frame())) == 2
    assert not any(e.state == "unmatched_halo_suppressed" for e in fusion.evidence)


def test_does_not_suppress_when_disabled() -> None:
    teacher_real = _pred((299.0, 110.0, 388.0, 360.0), 0.45, "teacher")
    teacher_halo = _pred((294.0, 106.0, 480.0, 360.0), 0.80, "teacher")
    person_real = _pred((299.0, 110.0, 388.0, 360.0), 0.90, "person")
    fusion = Fusion(
        _StubDetector([teacher_real, teacher_halo]),
        _StubDetector([person_real]),
        nms=0.50,
        association=0.35,
        role_confirmation_confidence=0.449,
        preserve_teacher_candidates=True,
    )
    assert fusion.suppress_unmatched_halos is False
    out = fusion.predict(_frame())
    assert len(out) == 2

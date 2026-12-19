"""Safety and suppression tests for V4 symmetric unmatched halo/torso duplicate filtering."""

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
        suppress_unmatched_halos=False,
    )
    out = fusion.predict(_frame())
    assert len(out) == 2

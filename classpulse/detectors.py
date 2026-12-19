"""Detector contract. Coordinates are pixel xyxy in the original source frame."""
from __future__ import annotations

import math
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Callable, Mapping, Protocol, Sequence

from .tracking import Box


@dataclass(frozen=True)
class Frame:
    identifier: int
    timestamp: float
    image: object
    decode_seconds: float = 0.0
    skipped_frames: int = 0
    source_pts_seconds: float | None = None

    def __post_init__(self) -> None:
        if self.identifier < 0 or not math.isfinite(self.timestamp) or self.timestamp < 0:
            raise ValueError("Invalid frame identifier or timestamp")
        if not math.isfinite(self.decode_seconds) or self.decode_seconds < 0 or self.skipped_frames < 0:
            raise ValueError("Invalid frame decode timing or skipped-frame count")


@dataclass(frozen=True)
class Prediction:
    frame_id: int
    timestamp: float
    box: Box
    model: str
    version: str
    label: str
    confidence: float
    provenance: str
    track_id: str | None = None
    contextual_score: float | None = None
    class_id: int | None = None
    coordinate_reference: str = "source_pixels_xyxy"

    def __post_init__(self) -> None:
        x1, y1, x2, y2 = self.box
        if not all(map(math.isfinite, self.box)) or x1 >= x2 or y1 >= y2:
            raise ValueError("Invalid pixel xyxy box")
        if not 0 <= self.confidence <= 1:
            raise ValueError("Invalid detector confidence")
        if self.class_id is not None and self.class_id < 0:
            raise ValueError("Class identifier must be non-negative")
        if not self.coordinate_reference:
            raise ValueError("Coordinate reference is required")


@dataclass(frozen=True)
class ModelSpec:
    identifier: str
    version: str
    backend: str
    checkpoint: Path
    label: str
    sha256: str | None = None
    task: str | None = None
    class_id: int | None = None

    @classmethod
    def from_config(cls, data: dict, root: Path) -> ModelSpec:
        path = (root / data["checkpoint"]).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Configured checkpoint must be inside the project")
        return cls(data["identifier"], data["version"], data["backend"], path, data["label"],
                   data.get("sha256"), data.get("task"), data.get("class_id"))


class Detector(Protocol):
    def predict(self, frame: Frame) -> Sequence[Prediction]: ...


class ModelError(RuntimeError):
    """Invalid or unavailable model integration."""


class LocalDetector:
    def __init__(self, spec: ModelSpec, threshold: float, device: str,
                 loader: Callable | None = None, *, candidate_threshold: float | None = None,
                 resolution: int | None = None, nms_iou: float = .7):
        if not 0 < threshold <= 1:
            raise ValueError("Confidence threshold must be in (0, 1]")
        self.spec = spec
        self.threshold = threshold if candidate_threshold is None else candidate_threshold
        if not math.isfinite(self.threshold) or not 0 < self.threshold <= 1:
            raise ValueError("Candidate confidence threshold must be in (0, 1]")
        self.device = device
        self.loader = loader
        self.resolution = None
        self.model = None
        self.class_id: int | None = None
        self.actual_device: str | None = None
        self.last_timing = {"preprocessing_ms": None, "inference_ms": None, "postprocessing_ms": None}
        self.initialization_ms = 0.0
        self._predict_calls = 0
        if not math.isfinite(nms_iou) or not 0 <= nms_iou <= 1:
            raise ValueError("NMS IoU must be in [0, 1]")
        self.nms_iou = nms_iou
        if resolution is not None:
            self.request_resolution(resolution)

    def _load(self) -> None:
        load_started = perf_counter()
        spec = self.spec
        if spec.backend != "ultralytics":
            raise ModelError(f"{spec.backend} requires a separate compatible detector adapter")
        if not spec.checkpoint.is_file() or spec.checkpoint.suffix.lower() != ".pt":
            raise ModelError(f"Provide an existing trusted local .pt checkpoint for {spec.identifier}")
        if spec.sha256 is not None:
            with spec.checkpoint.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != spec.sha256:
                raise ModelError(f"Registered checkpoint checksum mismatch for {spec.identifier}")
        try:
            loader = self.loader
            if loader is None:
                from ultralytics.models.yolo import YOLO
                loader = YOLO
            model = loader(str(spec.checkpoint))
            names = model.names
            task = getattr(model, "task", None)
        except (ImportError, OSError, RuntimeError, KeyError, AttributeError, ValueError, EOFError) as exc:
            raise ModelError(f"Cannot load {spec.identifier}. Verify backend and checkpoint compatibility") from exc
        pairs = names.items() if isinstance(names, Mapping) else enumerate(names)
        ids = [int(i) for i, name in pairs if str(name).strip().lower() == spec.label]
        if len(ids) != 1:
            raise ModelError(f"Expected exactly one {spec.label!r} class for {spec.identifier}")
        if spec.task is not None and task != spec.task:
            raise ModelError(f"Expected {spec.task!r} task for {spec.identifier}; checkpoint reports {task!r}")
        if spec.class_id is not None and ids[0] != spec.class_id:
            raise ModelError(f"Expected {spec.label!r} class ID {spec.class_id} for {spec.identifier}; found {ids[0]}")
        self.model, self.class_id = model, ids[0]
        self.initialization_ms = (perf_counter() - load_started) * 1000

    def request_resolution(self, pixels: int) -> None:
        if pixels < 32 or pixels > 2048 or pixels % 32:
            raise ValueError("Resolution must be a multiple of 32 between 32 and 2048")
        self.resolution = pixels

    def close(self) -> None:
        """Release a loaded backend after its one-shot session has completed."""
        self.model = None
        if self.device == "mps":
            try:
                import torch
                torch.mps.empty_cache()
            except (ImportError, AttributeError, RuntimeError):
                pass

    def predict(self, frame: Frame) -> list[Prediction]:
        if self.model is None:
            self._load()
        model = self.model
        predict = getattr(model, "predict", None)
        if not callable(predict):
            raise ModelError("Loaded detector cannot predict")
        started = perf_counter()
        options = {"imgsz": self.resolution} if self.resolution else {}
        try:
            import torch
            ctx = torch.inference_mode()
        except ImportError:
            torch = None
            from contextlib import nullcontext
            ctx = nullcontext()
        with ctx:
            results = predict(frame.image, conf=self.threshold, iou=self.nms_iou,
                              device=self.device, verbose=False, **options)
            result = next(iter(results), None) if isinstance(results, Iterable) else None
            elapsed_ms = (perf_counter() - started) * 1000
            speed = getattr(result, "speed", {}) or {}
            self.last_timing = {"preprocessing_ms": speed.get("preprocess"),
                                "inference_ms": speed.get("inference", elapsed_ms),
                                "postprocessing_ms": speed.get("postprocess")}
            predictor = getattr(self.model, "predictor", None)
            actual = getattr(predictor, "device", None) or getattr(self.model, "device", None)
            self.actual_device = str(actual) if actual is not None else f"requested:{self.device} (backend did not report actual device)"
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                out: list[Prediction] = []
            else:
                out = [
                    Prediction(frame.identifier, frame.timestamp, (float(x1), float(y1), float(x2), float(y2)),
                               self.spec.identifier, self.spec.version, self.spec.label,
                               float(score), self.spec.backend, class_id=int(label))
                    for label, score, (x1, y1, x2, y2) in zip(
                        boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist(), strict=True,
                    ) if int(label) == self.class_id
                ]
        del results, result, boxes
        self._predict_calls += 1
        if torch is not None and str(self.device).startswith("mps") and self._predict_calls % 150 == 0:
            mps_mod = getattr(torch, "mps", None)
            if mps_mod is not None and hasattr(mps_mod, "empty_cache"):
                mps_mod.empty_cache()
        return out



class SyntheticDetector:
    def __init__(self, frames: Mapping[int, Sequence[Prediction]]):
        self.frames = frames

    def predict(self, frame: Frame) -> Sequence[Prediction]:
        rows = self.frames.get(frame.identifier, ())
        if any(row.timestamp != frame.timestamp or row.frame_id != frame.identifier for row in rows):
            raise ValueError("Fixture prediction belongs to a different frame")
        return rows


def selective_crop_predict(
    detector: Detector,
    frame: Frame,
    crop_norm_xyxy: tuple[float, float, float, float],
    *,
    existing: Sequence[Prediction] = (),
    nms_iou: float = 0.55,
) -> list[Prediction]:
    """Run higher-detail crop inference on a normalized region and map boxes back to frame coords."""
    import numpy as np

    img = frame.image
    if not isinstance(img, np.ndarray) or img.ndim < 2:
        return list(existing)
    h, w = int(img.shape[0]), int(img.shape[1])
    if h < 16 or w < 16:
        return list(existing)
    nx1, ny1, nx2, ny2 = crop_norm_xyxy
    cx1 = max(0, min(w - 16, int(round(nx1 * w))))
    cy1 = max(0, min(h - 16, int(round(ny1 * h))))
    cx2 = max(cx1 + 16, min(w, int(round(nx2 * w))))
    cy2 = max(cy1 + 16, min(h, int(round(ny2 * h))))
    crop_img = img[cy1:cy2, cx1:cx2]
    crop_frame = Frame(
        identifier=frame.identifier,
        timestamp=frame.timestamp,
        image=crop_img,
        source_pts_seconds=frame.source_pts_seconds,
    )
    preds = detector.predict(crop_frame)
    mapped: list[Prediction] = list(existing)
    from dataclasses import replace as _dc_replace
    for p in preds:
        bx1, by1, bx2, by2 = p.box
        box = (bx1 + cx1, by1 + cy1, bx2 + cx1, by2 + cy1)
        mapped.append(_dc_replace(p, box=box))
    # Deduplicate overlapping boxes by highest confidence.
    kept: list[Prediction] = []
    for cand in sorted(mapped, key=lambda r: r.confidence, reverse=True):
        ax1, ay1, ax2, ay2 = cand.box
        a_area = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
        dup = False
        for k in kept:
            if k.label != cand.label:
                continue
            bx1, by1, bx2, by2 = k.box
            ix1, iy1 = max(ax1, bx1), max(ay1, by1)
            ix2, iy2 = min(ax2, bx2), min(ay2, by2)
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            b_area = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
            union = a_area + b_area - inter
            if union > 0 and (inter / union) > nms_iou:
                dup = True
                break
        if not dup:
            kept.append(cand)
    return kept

"""Validated experimental inference profiles and deterministic fingerprints."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class InferenceProfile:
    identifier: str
    image_size: int
    candidate_confidence: float
    role_confirmation_confidence: float
    nms_iou: float
    sampling_fps: int
    tracking_association_iou: float = .35

    def __post_init__(self) -> None:
        if not self.identifier or self.image_size not in {640, 800, 960}:
            raise ValueError("Profile needs an ID and image_size in {640, 800, 960}")
        if self.candidate_confidence not in {.10, .20, .30}:
            raise ValueError("candidate_confidence must be one of 0.10, 0.20, 0.30")
        if not math.isfinite(self.role_confirmation_confidence) or not 0 < self.role_confirmation_confidence <= 1:
            raise ValueError("role_confirmation_confidence must be in (0, 1]")
        if self.nms_iou not in {.50, .60, .70}:
            raise ValueError("nms_iou must be one of 0.50, 0.60, 0.70")
        if self.sampling_fps not in {2, 5, 10, 15, 30}:
            raise ValueError("sampling_fps must be one of 2, 5, 10, 15, 30")
        if not math.isfinite(self.tracking_association_iou) or not 0 <= self.tracking_association_iou <= 1:
            raise ValueError("tracking_association_iou must be in [0, 1]")

    def fingerprint(self) -> str:
        encoded = json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()


def load_profiles(path: Path) -> tuple[str, dict[str, InferenceProfile]]:
    data = json.loads(path.read_text())
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported inference profile schema_version")
    profiles = {}
    for item in data.get("profiles", []):
        row = dict(item)
        identifier = row.pop("id")
        row.setdefault("tracking_association_iou", data.get("defaults", {}).get("tracking_association_iou", .35))
        profile = InferenceProfile(identifier, **row)
        if identifier in profiles:
            raise ValueError(f"Duplicate inference profile: {identifier}")
        profiles[identifier] = profile
    baseline = data.get("defaults", {}).get("baseline")
    if not profiles or baseline not in profiles:
        raise ValueError("Inference profiles must define a valid baseline")
    return baseline, profiles

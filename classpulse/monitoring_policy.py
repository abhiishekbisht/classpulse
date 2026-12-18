"""Validated institutional punctuality settings with an atomic local revision history."""
from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

POLICY_FILE = Path("private-data/runtime/monitoring_policy.json")


class MonitoringPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arrival_grace_seconds: float = Field(ge=0, le=1800)
    arrival_window_seconds: float = Field(gt=0, le=3300)
    arrival_confirmation_seconds: float = Field(ge=1, le=120)
    early_end_cutoff_seconds: float = Field(ge=0, le=1800)
    departure_confirmation_seconds: float = Field(ge=1, le=900)
    presence_criterion: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_windows(self) -> MonitoringPolicy:
        if self.arrival_grace_seconds > self.arrival_window_seconds:
            raise ValueError("Arrival grace cannot exceed the arrival window")
        return self

    @classmethod
    def from_legacy_config(cls, config: dict[str, dict[str, float]]) -> MonitoringPolicy:
        punctuality, presence = config["punctuality"], config["presence"]
        return cls(
            arrival_grace_seconds=punctuality["on_time_grace_min"] * 60,
            arrival_window_seconds=punctuality["not_attended_after_min"] * 60,
            arrival_confirmation_seconds=presence["arrival_confirm_sec"],
            early_end_cutoff_seconds=punctuality["early_end_cutoff_min"] * 60,
            departure_confirmation_seconds=presence["departure_confirm_sec"],
            presence_criterion=punctuality["presence_criterion"],
        )

    def apply(self, config: dict[str, dict[str, float]]) -> None:
        config["presence"].update(arrival_confirm_sec=self.arrival_confirmation_seconds,
                                  departure_confirm_sec=self.departure_confirmation_seconds)
        config["punctuality"].update(
            on_time_grace_min=self.arrival_grace_seconds / 60,
            not_attended_after_min=self.arrival_window_seconds / 60,
            early_end_cutoff_min=self.early_end_cutoff_seconds / 60,
            presence_criterion=self.presence_criterion,
        )


def policy_revisions(root: Path) -> list[dict[str, Any]]:
    try:
        return json.loads((root / POLICY_FILE).read_text())
    except FileNotFoundError:
        return []


def update_policy(root: Path, policy: MonitoringPolicy, actor: str) -> dict[str, Any]:
    path = root / POLICY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        revisions = policy_revisions(root)
        values = policy.model_dump()
        if revisions and revisions[-1]["policy"] == values:
            return revisions[-1]
        record = dict(revision=len(revisions) + 1, policy=values, changed_by=actor,
                      changed_at=datetime.now(timezone.utc).isoformat())
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as fp:
            temp = Path(fp.name)
            try:
                json.dump([*revisions, record], fp, indent=2)
                fp.flush()
                os.fsync(fp.fileno())
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return record
    finally:
        os.close(descriptor)

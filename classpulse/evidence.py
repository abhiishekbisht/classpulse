"""Secure local storage and verified retrieval for permitted event/confirmation frames."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import tempfile
import uuid

from .recording_authorization import open_private_file


class EvidenceError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def is_pixel_image(image: object) -> bool:
    """Return True only for an actual decoded 2D/3D numeric image array."""
    if image is None or not hasattr(image, "shape") or not hasattr(image, "tobytes"):
        return False
    shape = getattr(image, "shape", ())
    ndim = getattr(image, "ndim", len(shape) if isinstance(shape, tuple) else 0)
    if ndim not in (2, 3) or len(shape) < 2:
        return False
    return int(shape[0]) > 0 and int(shape[1]) > 0


def encode_png_frame(image: object) -> bytes:
    """Encode an actual decoded pixel image as PNG bytes without fabricating content."""
    import cv2
    import numpy as np

    if not isinstance(image, np.ndarray) or not is_pixel_image(image):
        raise ValueError("Cannot encode non-pixel frame as image evidence")
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Failed to encode frame image as PNG")
    return encoded.tobytes()


def compute_expiry_utc(
    *,
    captured_at: datetime | None = None,
    retention_days: int | None = None,
    valid_until: str | None = None,
) -> str | None:
    """Return the strictest ISO-8601 UTC retention expiry from grant terms."""
    now = captured_at or datetime.now(timezone.utc)
    candidates: list[datetime] = []
    if retention_days is not None:
        candidates.append(now + timedelta(days=int(retention_days)))
    if valid_until:
        parsed = datetime.fromisoformat(valid_until)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        candidates.append(parsed.astimezone(timezone.utc))
    if not candidates:
        return None
    return min(candidates).isoformat()


def is_expired(expires_at_utc: str | None, *, now: datetime | None = None) -> bool:
    if not expires_at_utc:
        return False
    expiry = datetime.fromisoformat(expires_at_utc)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return current >= expiry


class EvidenceStore:
    """Persist and verify actual frame PNG bytes under private runtime storage."""

    def __init__(self, runtime: Path) -> None:
        self.runtime = Path(runtime)
        self.root = self.runtime / "evidence"

    def save_frame(
        self,
        *,
        evidence_id: str | None = None,
        session_id: str,
        report_id: str,
        report_revision: int,
        frame_role: str,
        event_type: str,
        source_timestamp: float,
        image: object,
        source_pts_seconds: float | None = None,
        frame_index: int | None = None,
        recording_id: str | None = None,
        source_mode: str = "recorded_neural",
        retention_days: int | None = None,
        valid_until: str | None = None,
    ) -> dict:
        png_bytes = encode_png_frame(image)
        captured = datetime.now(timezone.utc)
        expires_at = compute_expiry_utc(
            captured_at=captured,
            retention_days=retention_days,
            valid_until=valid_until,
        )
        eid = evidence_id or f"ev-{uuid.uuid4().hex}"
        session_dir = self.root / session_id
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        session_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        relpath = f"{session_id}/{eid}.png"
        target = self.root / relpath
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=session_dir, prefix=".ev-", suffix=".png", delete=False) as tmp:
                tmp_path = Path(tmp.name)
                tmp.write(png_bytes)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.chmod(tmp_path, 0o600)
            tmp_path.replace(target)
            tmp_path = None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

        digest = hashlib.sha256(png_bytes).hexdigest()
        return {
            "evidence_id": eid,
            "session_id": session_id,
            "report_id": report_id,
            "report_revision": int(report_revision),
            "recording_id": recording_id,
            "source_mode": source_mode,
            "frame_role": frame_role,
            "event_type": event_type,
            "event_at": float(source_timestamp),
            "source_timestamp": float(source_timestamp),
            "source_pts_seconds": float(source_pts_seconds) if source_pts_seconds is not None else None,
            "frame_index": int(frame_index) if frame_index is not None else None,
            "source": recording_id or source_mode,
            "reference": f"evidence:{eid}",
            "captured_at_utc": captured.isoformat(),
            "expires_at_utc": expires_at,
            "content_type": "image/png",
            "byte_size": len(png_bytes),
            "content_sha256": digest,
            "file_relpath": relpath,
            "stored_image": True,
            "purpose_required": "evidence_retention",
        }

    def load_image_bytes(self, record: dict, *, now: datetime | None = None) -> bytes:
        if not record.get("stored_image") or not record.get("file_relpath"):
            raise EvidenceError(404, "No stored pixel frame exists for this evidence record.")
        if is_expired(record.get("expires_at_utc"), now=now):
            raise EvidenceError(410, "Evidence retention period has expired.")
        target = self.root / str(record["file_relpath"])
        try:
            with open_private_file(self.root, target) as stream:
                payload = stream.read()
        except FileNotFoundError as exc:
            raise EvidenceError(404, "Saved evidence image file is missing.") from exc
        except (OSError, ValueError) as exc:
            raise EvidenceError(403, "Evidence image path is inaccessible.") from exc
        expected = record.get("content_sha256")
        if not expected or hashlib.sha256(payload).hexdigest() != expected:
            raise EvidenceError(409, "Saved evidence image checksum mismatch.")
        return payload

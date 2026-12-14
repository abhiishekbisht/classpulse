"""Local recording permissions. Only the filesystem reviewer can supply institutional evidence."""
import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

PURPOSES = {
    "media_validation",
    "local_playback",
    "lecture_analysis",
    "evidence_retention",
    "evidence_export",
    "exam_diagnostics",
}
GENERATED = "application_generated_test"
RESTRICTED_DIGESTS = "private-data/recording-authorizations/previously-restricted.sha256"


def is_previously_restricted(root, checksum: str | None) -> bool:
    if not checksum:
        return False
    path = Path(root) / RESTRICTED_DIGESTS
    try:
        return checksum.lower() in {line.strip().lower() for line in path.read_text().splitlines()
                                    if line.strip() and not line.lstrip().startswith("#")}
    except FileNotFoundError:
        return False


@contextmanager
def open_private_file(root, path):
    """Walk from a trusted root without following links, then pin a regular file."""
    parts = path.relative_to(root).parts
    if not parts or ".." in parts:
        raise ValueError("Unsafe recording path")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root, dir_flags)
    try:
        for name in parts[:-1]:
            child = os.open(name, dir_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Expected a regular file")
        yield stream


@dataclass(frozen=True)
class Access:
    category: str
    status: str
    detail: str
    checksum: str = ""
    purposes: frozenset = frozenset()
    recording_kind: str = "unknown"
    retention_days: int | None = None
    valid_until: str | None = None

    @property
    def allows_lecture(self):
        return ("lecture_analysis" in self.purposes and
                self.recording_kind in ("lecture", "generated_fixture"))

    @property
    def allows_evidence_capture(self):
        return self.allows_lecture and "evidence_retention" in self.purposes

    @property
    def allows_evidence_retrieval(self):
        return ("evidence_retention" in self.purposes and
                self.recording_kind in ("lecture", "generated_fixture"))

    @property
    def allows_exam_diagnostics(self):
        return ("exam_diagnostics" in self.purposes and
                self.recording_kind in ("exam", "generated_fixture"))


def recording_access(root, row):
    if is_previously_restricted(root, row["checksum"]):
        return Access("institutional_pending", "pending",
                      "This recording was restricted before the application reset; local test confirmation cannot unlock it.")
    if row["source"] == GENERATED:
        return Access(GENERATED, "generated", "Created by the local blank-video generator.",
                      row["checksum"], frozenset(PURPOSES), "generated_fixture", retention_days=7)

    if row.get("source_category") == "local_test_permitted":
        return Access("local_test_permitted", "local_test", "Permitted local test footage.",
                      row["checksum"], frozenset({"media_validation", "local_playback", "lecture_analysis"}),
                      "lecture")

    folder = root / "private-data" / "recording-authorizations"
    pending = "institutional_pending"
    try:
        with open_private_file(root, folder / (row["id"] + ".json")) as stream:
            payload = stream.read(65537)
    except FileNotFoundError:
        return Access(pending, "pending", "Institutional permission review is pending.")
    except (OSError, ValueError):
        return Access(pending, "pending", "Local authorization record is inaccessible.")
    try:
        if len(payload) > 65536:
            raise ValueError
        grant = json.loads(payload)
        if (grant["recording_id"] != row["id"] or grant["permission_verified"] is not True
                or not all(isinstance(grant[key], str) and grant[key].strip()
                           for key in ("institution", "reviewed_by"))
                or not re.fullmatch("[a-f0-9]{64}", grant["recording_sha256"])
                or (row["checksum"] and grant["recording_sha256"] != row["checksum"])):
            raise ValueError
        start, end = (datetime.fromisoformat(grant[key]) for key in ("valid_from", "valid_until"))
        if not start <= datetime.now(timezone.utc) < end:
            return Access(pending, "pending", "Institutional permission is outside its validity period.")
        purposes = grant["purposes"]
        if not isinstance(purposes, list) or not purposes or not set(purposes) <= PURPOSES:
            raise ValueError
        name = grant["evidence_file"]
        if not name or name != Path(name).name or name in {".", ".."}:
            raise ValueError
        with open_private_file(root, folder / "evidence" / name) as evidence:
            if (not os.fstat(evidence.fileno()).st_size
                    or hashlib.file_digest(evidence, "sha256").hexdigest() != grant["evidence_sha256"]):
                raise ValueError
        kind = grant.get("recording_kind", "unknown")
        if kind not in ("lecture", "exam", "unknown"):
            raise ValueError
        retention_days = grant.get("retention_days")
        if retention_days is not None:
            if isinstance(retention_days, bool) or not isinstance(retention_days, int) or retention_days <= 0:
                raise ValueError
        if "evidence_retention" in purposes and retention_days is None and grant.get("valid_until") is None:
            raise ValueError
        return Access("institutional_authorized", "reviewer_verified",
                      "Permission attested by a local reviewer. Evidence checks passed.",
                      grant["recording_sha256"], frozenset(purposes), kind,
                      retention_days=retention_days, valid_until=grant.get("valid_until"))
    except (OSError, TypeError, ValueError, KeyError, OverflowError):
        return Access(pending, "pending", "Authorization record or supporting evidence failed local checks.")

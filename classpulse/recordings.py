"""Private recording catalog, evidence-gated validation and playback."""
from dataclasses import dataclass
from typing import Callable
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import uuid
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .recording_authorization import GENERATED, open_private_file, recording_access
from .recording_video import fingerprint, inspect_video, write_blank_mp4


@dataclass(frozen=True)
class AnalysisSource:
    decoder_path: str
    duration: float
    check_access: Callable[[], None]
    evidence_allowed: bool = False
    evidence_retention_days: int | None = None
    evidence_valid_until: str | None = None


class RecordingError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class UploadCoordinator:
    """Coordinate concurrent upload slots and atomic free-space reservations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = 0
        self._reservations: dict[str, int] = {}

    def begin(
        self,
        uploads_dir: Path,
        expected_bytes: int,
        min_free_bytes: int,
        *,
        max_concurrent: int = 2,
    ) -> str:
        uploads_dir.mkdir(parents=True, exist_ok=True)
        expected = max(0, int(expected_bytes))
        with self._lock:
            if self._active >= max_concurrent:
                raise RecordingError(429, "Too many concurrent uploads in progress; retry shortly.")
            free = shutil.disk_usage(uploads_dir).free
            reserved_total = sum(self._reservations.values())
            if free - reserved_total - expected < min_free_bytes:
                raise RecordingError(507, "Insufficient free disk space after active upload reservations.")
            token = uuid.uuid4().hex
            self._active += 1
            self._reservations[token] = expected
            return token

    def ensure_additional(
        self,
        token: str,
        uploads_dir: Path,
        written_bytes: int,
        min_free_bytes: int,
    ) -> None:
        with self._lock:
            free = shutil.disk_usage(uploads_dir).free
            other_reserved = sum(v for k, v in self._reservations.items() if k != token)
            self._reservations[token] = max(self._reservations.get(token, 0), int(written_bytes))
            if free - other_reserved < min_free_bytes:
                raise RecordingError(507, "Insufficient free disk space for upload.")

    def release(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            if token in self._reservations:
                self._reservations.pop(token, None)
                self._active = max(0, self._active - 1)

    def state(self) -> dict[str, int]:
        with self._lock:
            return {"active": self._active, "reserved_bytes": sum(self._reservations.values())}


RECORDS = """SELECT r.*, v.result FROM recordings r
             LEFT JOIN recording_validations v ON r.id=v.recording_id"""
EXTENSIONS = {'.mp4', '.mov', '.avi', '.mkv'}

class RecordingCatalog:
    def __init__(self, root, runtime=None):
        self.root = Path(root).resolve()
        self.runtime = Path(runtime or self.root / 'private-data' / 'runtime')
        self.roots = [self.root / x for x in ('recording', 'recordings', 'private-data/recording', 'private-data/recordings')]
        self.uploads = self.root / 'private-data' / 'recordings' / 'uploads'
        self.generated = self.root / 'private-data' / 'generated-recordings'
        self.db = self.runtime / 'recordings.sqlite3'

    def connect(self):
        self.runtime.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db)
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS recordings (id TEXT PRIMARY KEY, path TEXT UNIQUE, name TEXT, size INTEGER, checksum TEXT, source TEXT, created TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS recording_validations (recording_id TEXT PRIMARY KEY, result TEXT NOT NULL)')
        return db

    def _open(self, row):
        path = Path(row["path"])
        roots = [self.generated] if row["source"] == GENERATED else self.roots
        if not any(path.is_relative_to(base) for base in roots) or ".." in path.parts:
            raise RecordingError(403, "Recording path is outside its allowed storage.")
        return open_private_file(self.root, path)

    def public(self, row):
        access = recording_access(self.root, row)
        result = json.loads(row["result"]) if row["result"] else {}
        status = "awaiting_validation" if access.purposes else "blocked"
        message = access.detail
        if "media_validation" in access.purposes:
            message = "Ready for authorized validation."
        elif access.purposes:
            message = "Playback requires prior validation or reviewer permission for media validation."
        if result and access.purposes:
            try:
                with self._open(row) as stream:
                    current = (result["fingerprint"] == fingerprint(stream)
                               and result["checksum"] == access.checksum)
            except (OSError, ValueError, RecordingError):
                current = False
            if current:
                status = "validated" if result["valid"] else "invalid"
                message = result["message"]
            else:
                status, message = "changed", "Recording or permission changed. Validate again."
        if status not in {"validated", "invalid"}:
            result = {}
        fields = ("duration", "width", "height", "frame_rate", "video_stream_available",
                  "first_frame_decoded", "decoder_compatible", "decoder", "media_type")
        width, height = result.get("width"), result.get("height")
        return dict(id=row["id"], filename=row["name"], display_name=row["name"], size=row["size"],
                    checksum=row["checksum"] or result.get("checksum"), source_category=access.category,
                    ingestion_source=row["source"], discovered_at=row["created"],
                    authorization_status=access.status, authorization_detail=access.detail,
                    can_validate="media_validation" in access.purposes,
                    can_analyze=access.allows_lecture and status == "validated",
                    can_play="local_playback" in access.purposes and status == "validated",
                    can_retain_evidence=access.allows_evidence_capture and status == "validated",
                    can_diagnose_exam=access.allows_exam_diagnostics and status == "validated",
                    processing_status=status, recording_type="blank fixture" if row["source"] == GENERATED else access.recording_kind,
                    resolution=[width, height] if width and height else None, validation=message,
                    **{key: result.get(key) for key in fields})

    def add(self, path, source, checksum=None):
        if source not in {"uploaded", "discovered"}:
            raise ValueError("Generated recordings must originate from the local fixture generator.")
        return self._insert(Path(path), source, checksum)

    def _insert(self, path, source, checksum):
        duplicate = False
        with self.connect() as db:
            old = db.execute('SELECT id FROM recordings WHERE path=?', (str(path),)).fetchone()
            if old is None and source == "uploaded":
                old = db.execute('SELECT id FROM recordings WHERE checksum=? AND source=?',
                                 (checksum, source)).fetchone()
                duplicate = old is not None
            if old:
                ident = old["id"]
            else:
                ident = uuid.uuid4().hex
                db.execute('INSERT INTO recordings VALUES (?,?,?,?,?,?,?)',
                           (ident, str(path), path.name, path.stat().st_size, checksum, source,
                            datetime.now(timezone.utc).isoformat()))
        return self.get(ident), duplicate

    def generate_blank(self):
        if self.generated.resolve() != self.generated:
            raise RecordingError(403, "Unsafe fixture storage directory.")
        self.generated.mkdir(parents=True, mode=0o700, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=self.generated))
        path = folder / "blank.mp4"
        try:
            write_blank_mp4(path)
            with open_private_file(self.root, path) as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            return self._insert(path, GENERATED, checksum)[0]
        except Exception:
            path.unlink(missing_ok=True)
            folder.rmdir()
            raise

    def scan(self):
        count = 0
        for base in self.roots:
            if not base.is_dir() or base.is_symlink() or not base.resolve().is_relative_to(self.root):
                continue
            for current, dirs, files in os.walk(base, followlinks=False):
                depth = len(Path(current).relative_to(base).parts)
                dirs[:] = [d for d in dirs if not (Path(current)/d).is_symlink() and depth < 4 and (Path(current)/d) != self.uploads]
                for name in files:
                    path = Path(current)/name
                    if path.suffix.lower() not in EXTENSIONS or path.is_symlink() or not path.is_file():
                        continue
                    if not path.resolve().is_relative_to(base.resolve()):
                        continue
                    self.add(path.resolve(), 'discovered')
                    count += 1
                    if count >= 10000:
                        return count
        return count

    def list(self):
        with self.connect() as db:
            return [self.public(row) for row in db.execute(RECORDS + ' ORDER BY r.created DESC')]

    def _row(self, ident):
        with self.connect() as db:
            return db.execute(RECORDS + ' WHERE r.id=?', (ident,)).fetchone()

    def get(self, ident):
        row = self._row(ident)
        return self.public(row) if row else None

    @contextmanager
    def _authorized(self, ident, purpose):
        row = self._row(ident)
        if row is None:
            raise RecordingError(404, "Recording not found.")
        access = recording_access(self.root, row)
        if purpose not in access.purposes:
            raise RecordingError(403, f"{access.detail} Permission for {purpose} is required.")
        if purpose == "lecture_analysis" and not access.allows_lecture:
            raise RecordingError(403, "Lecture analysis requires a reviewer-classified single-teacher lecture.")
        with ExitStack() as files:
            try:
                stream = files.enter_context(self._open(row))
            except (OSError, ValueError) as exc:
                raise RecordingError(409, "Recording is missing, unreadable or no longer stored safely.") from exc
            yield row, stream, access

    def validate(self, ident):
        with self._authorized(ident, "media_validation") as (row, stream, access):
            before = fingerprint(stream)
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            if checksum != access.checksum:
                raise RecordingError(403, "Recording bytes do not match the authorization. Review the source.")
            if fingerprint(stream) != before:
                raise RecordingError(409, "Recording changed during the checksum check. Validate again.")
            stream.seek(0)
            try:
                result = inspect_video(stream)
            except ImportError as exc:
                raise RecordingError(503, "Install requirements-ml.txt in the dashboard environment to validate video.") from exc
            if fingerprint(stream) != before:
                raise RecordingError(409, "Recording changed during validation. Retry with a stable file.")
            result.update(checksum=checksum, fingerprint=before)
            with self.connect() as db:
                db.execute('INSERT OR REPLACE INTO recording_validations VALUES (?,?)', (ident, json.dumps(result)))
        return self.get(ident)

    @contextmanager
    def analysis(self, ident):
        with self._authorized(ident, "lecture_analysis") as (row, stream, access):
            result = json.loads(row["result"]) if row["result"] else {}
            if not result.get("valid") or result["checksum"] != access.checksum:
                raise RecordingError(409, "Validate the approved recording before analysis.")

            def check_access():
                current = recording_access(self.root, row)
                if current != access:
                    raise RecordingError(403, "Recording permission expired, changed or was revoked. Analysis stopped.")
                if result["fingerprint"] != fingerprint(stream):
                    raise RecordingError(409, "Recording changed after validation. Analysis stopped.")

            check_access()
            yield AnalysisSource(f"/dev/fd/{stream.fileno()}", result["duration"], check_access,
                                 evidence_allowed=access.allows_evidence_capture,
                                 evidence_retention_days=access.retention_days,
                                 evidence_valid_until=access.valid_until)

    @contextmanager
    def exam_diagnostic(self, ident):
        with self._authorized(ident, "exam_diagnostics") as (row, stream, access):
            if not access.allows_exam_diagnostics:
                raise RecordingError(403, "Exam diagnostic inference requires exam_diagnostics authorization.")
            result = json.loads(row["result"]) if row["result"] else {}
            if not result.get("valid") or result["checksum"] != access.checksum:
                raise RecordingError(409, "Validate the approved recording before running exam diagnostics.")

            def check_access():
                current = recording_access(self.root, row)
                if current != access:
                    raise RecordingError(403, "Recording permission expired, changed or was revoked. Diagnostic stopped.")
                if result["fingerprint"] != fingerprint(stream):
                    raise RecordingError(409, "Recording changed after validation. Diagnostic stopped.")

            check_access()
            yield AnalysisSource(f"/dev/fd/{stream.fileno()}", result["duration"], check_access)

    def require_evidence_access(self, ident: str):
        row = self._row(ident)
        if row is None:
            raise RecordingError(403, "Source recording is missing; evidence access denied.")
        access = recording_access(self.root, row)
        if not access.allows_evidence_retrieval:
            raise RecordingError(403, f"{access.detail} Permission for evidence_retention is required.")
        if row["checksum"] and access.checksum and row["checksum"] != access.checksum:
            raise RecordingError(403, "Recording digest mismatch; evidence access denied.")
        return access

    @contextmanager
    def media(self, ident):
        with self._authorized(ident, "local_playback") as (row, stream, access):
            result = json.loads(row["result"]) if row["result"] else {}
            if (not result.get("valid") or result["checksum"] != access.checksum
                    or result["fingerprint"] != fingerprint(stream)):
                raise RecordingError(409, "Validate the current recording successfully before playback.")
            yield stream, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a blank local test video in the recording library.")
    parser.add_argument("action", choices=["generate-blank"])
    parser.parse_args()
    catalog = RecordingCatalog(Path(__file__).resolve().parents[1])
    print(json.dumps(catalog.generate_blank(), indent=2))

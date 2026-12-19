"""Bounded SQLAlchemy repositories for the active ClassPulse Studio workflow."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import String, cast, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .database import ROOT, get_engine
from .models import AnalysisOutput, AnalysisSession, Observation, Recording
from .report_archive import FORMATS, archive_folder, archived_formats, assess_archive, load_inventory


def _sid(value: str | uuid.UUID) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(value)


@dataclass(frozen=True)
class AnalysisIdentity:
    source_type: str
    model_profile: str
    recording_id: str | None
    recording_name: str | None
    recording_metadata: dict[str, float | int | None] | None
    occurrence_id: uuid.UUID | None
    classroom_id: uuid.UUID | None
    recording_offset_seconds: float | None


@dataclass(frozen=True)
class ValidatedOutput:
    output_type: str
    path: Path
    size: int
    sha256: str


class StudioRepository:
    def __init__(self):
        self.engine = get_engine()

    def create_recording(self, *, name: str, path: Path, checksum: str, size: int, source: str = "uploaded", local_test_permitted: bool = False, original_filename: str | None = None) -> tuple[Recording, bool]:
        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            existing = db.scalar(select(Recording).where(Recording.storage_path == str(path)))
            if existing is None and source == "uploaded":
                existing = db.scalar(select(Recording).where(Recording.checksum_sha256 == checksum,
                                                              Recording.ingestion_source == source))
            if existing:
                return existing, True
            item = Recording(original_filename=original_filename or name, storage_path=str(path), checksum_sha256=checksum,
                             file_size_bytes=size, ingestion_source=source,
                             source_category=("application_generated_test" if source == "application_generated_test"
                                              else "local_test_permitted" if local_test_permitted
                                              else "institutional_pending"))
            db.add(item)
            db.flush()
            db.refresh(item)
            return item, False

    def get_recording(self, ident: str) -> Recording | None:
        with Session(self.engine) as db:
            return db.scalar(select(Recording).where(Recording.id == _sid(ident)))

    def list_recordings(self) -> list[Recording]:
        with Session(self.engine) as db:
            return list(db.scalars(select(Recording).order_by(Recording.created_at.desc())))

    def save_validation(self, ident: str, result: dict) -> None:
        from sqlalchemy.orm import Session
        with Session(self.engine) as db, db.begin():
            row = db.get(Recording, _sid(ident))
            if row is None:
                raise KeyError(ident)
            row.validation_data = result
            row.validation_status = "valid" if result.get("valid") else "invalid"
            row.duration_seconds = result.get("duration")
            row.width = result.get("width")
            row.height = result.get("height")
            row.source_fps = result.get("frame_rate")

    def validation(self, ident: str) -> dict:
        row = self.get_recording(ident)
        return dict(row.validation_data or {}) if row else {}

    def create_analysis(
        self,
        session_id: str,
        recording_id: str | None,
        model_profile: str = "hybrid_g",
        source_type: str = "upload",
        classroom_id: str | None = None,
        lecture_occurrence_id: str | None = None,
        recording_offset_seconds: float | None = None,
    ) -> None:
        identity = dict(id=_sid(session_id), recording_id=_sid(recording_id) if recording_id else None,
                        classroom_id=_sid(classroom_id) if classroom_id else None,
                        lecture_occurrence_id=_sid(lecture_occurrence_id) if lecture_occurrence_id else None,
                        recording_offset_seconds=recording_offset_seconds, source_type=source_type,
                        model_profile=model_profile)
        with Session(self.engine) as db, db.begin():
            db.execute(insert(AnalysisSession).values(**identity, lifecycle_status="CREATED")
                       .on_conflict_do_nothing(index_elements=["id"]))
            row = db.get(AnalysisSession, identity["id"])
            if row is None or any(getattr(row, key) != value for key, value in identity.items()):
                raise ValueError("Analysis session is already registered with different inputs")

    def save_snapshot(self, snapshot: dict) -> None:
        from sqlalchemy.orm import Session
        with Session(self.engine) as db, db.begin():
            row = db.get(AnalysisSession, _sid(snapshot["session_id"]))
            if row is None:
                row = AnalysisSession(id=_sid(snapshot["session_id"]), source_type="upload", model_profile="hybrid_g")
                db.add(row)
            self._apply_snapshot(row, snapshot)

    @staticmethod
    def _apply_snapshot(row: AnalysisSession, snapshot: dict) -> None:
        status = snapshot.get("lifecycle", "CREATED")
        row.lifecycle_status = status
        duration = float(snapshot.get("duration", 0.0) or 0.0)
        elapsed = float(snapshot.get("elapsed", 0.0) or 0.0)
        row.analysis_progress = min(1.0, max(0.0, elapsed / duration)) if duration > 0 else 0.0
        row.error_message = snapshot.get("error") or snapshot.get("report_error")
        row.snapshot = snapshot
        if status in {"RUNNING", "COMPLETED", "FAILED", "CANCELLED"} and row.started_at is None:
            row.started_at = datetime.now(timezone.utc)
        if status in {"COMPLETED", "FAILED", "CANCELLED"} and row.completed_at is None:
            row.completed_at = datetime.now(timezone.utc)

    def analysis_identity(self, session_id: str) -> AnalysisIdentity | None:
        with Session(self.engine) as db:
            row = db.get(AnalysisSession, _sid(session_id))
            if row is None:
                return None
            rec = row.recording
            return AnalysisIdentity(source_type=row.source_type, model_profile=row.model_profile,
                                    recording_id=rec.id.hex if rec else None,
                                    recording_name=rec.original_filename if rec else None,
                                    recording_metadata=dict(duration=rec.duration_seconds, width=rec.width,
                                                            height=rec.height, source_fps=rec.source_fps) if rec else None,
                                    occurrence_id=row.lecture_occurrence_id, classroom_id=row.classroom_id,
                                    recording_offset_seconds=row.recording_offset_seconds)

    def complete_report(self, snapshot: dict, outputs: list[ValidatedOutput]) -> None:
        """Publish readiness and the artifact registry in the same transaction."""
        sid = _sid(snapshot["session_id"])
        with Session(self.engine) as db, db.begin():
            row = db.get(AnalysisSession, sid, with_for_update=True)
            if row is None:
                raise ValueError("Analysis session is missing")
            for output in outputs:
                existing = db.scalar(select(AnalysisOutput).where(
                    AnalysisOutput.analysis_session_id == sid,
                    AnalysisOutput.output_type == output.output_type,
                    AnalysisOutput.local_file_path == str(output.path),
                ).order_by(AnalysisOutput.id).limit(1))
                if existing is None:
                    db.add(AnalysisOutput(
                        analysis_session_id=sid, output_type=output.output_type,
                        local_file_path=str(output.path), file_size_bytes=output.size, checksum_sha256=output.sha256,
                    ))
                else:
                    existing.file_size_bytes = output.size
                    existing.checksum_sha256 = output.sha256
            self._apply_snapshot(row, snapshot)

    def append_observations(self, session_id: str, rows: list[dict]) -> None:
        if not rows:
            return
        with self.engine.begin() as conn:
            values = []
            for item in rows:
                detections = item.get("detections") or []
                canonical = item.get("observation")
                primary = detections[0] if detections else {}
                box = (canonical["display"]["box"] if canonical else
                       primary.get("bbox") or primary.get("box_xyxy") or primary.get("xyxy")) or [None] * 4
                role = "teacher" if item.get("role_confirmed") else item.get("teacher_present")
                evidence = {key: item.get(key) for key in ("candidate_count", "observation_state", "camera_health", "confidence_color")}
                if canonical:
                    evidence["observation"] = canonical
                values.append(dict(
                    analysis_session_id=_sid(session_id), source_frame_index=int(item.get("source_frame_index", item["seq"])),
                    source_timestamp_seconds=item.get("source_video_seconds"), elapsed_seconds=float(item.get("elapsed", 0)),
                    track_id=canonical["track_id"] if canonical else primary.get("track_id"),
                    width=item.get("frame_width"), height=item.get("frame_height"),
                    detections=detections, teacher_present=item.get("teacher_present"),
                    detector_confidence=item.get("confidence"), confidence_percent=item.get("confidence_percent"),
                    confidence_color=item.get("confidence_color"), candidate_count=int(item.get("candidate_count", 0)),
                    role_confirmed=bool(item.get("role_confirmed")), observation_state=item.get("observation_state"),
                    camera_health=item.get("camera_health"), teaching_role_state=role,
                    bbox_x1=box[0], bbox_y1=box[1], bbox_x2=box[2], bbox_y2=box[3],
                    heuristic_evidence=evidence, observation_type="sampled_frame"))
            stmt = insert(Observation).values(values)
            stmt = stmt.on_conflict_do_update(index_elements=["analysis_session_id", "source_frame_index"],
                set_={key: getattr(stmt.excluded, key) for key in values[0] if key not in {"analysis_session_id", "source_frame_index"}})
            conn.execute(stmt)

    def observation_count(self, session_id: str) -> int:
        from sqlalchemy import func
        with self.engine.connect() as conn:
            return int(conn.scalar(select(func.count()).select_from(Observation).where(Observation.analysis_session_id == _sid(session_id))) or 0)

    def observation_checkpoint(self, session_id: str) -> tuple[int, int, float]:
        from sqlalchemy import func
        stmt = select(func.count(), func.max(Observation.source_frame_index), func.max(Observation.elapsed_seconds))
        with self.engine.connect() as conn:
            count, seq, elapsed = conn.execute(stmt.where(Observation.analysis_session_id == _sid(session_id))).one()
        return int(count), int(seq) + 1 if seq is not None else 0, float(elapsed or 0.)

    def repeated_decode_failure(self, recording_id: str) -> str | None:
        """Recognize the same early decoder stop on consecutive analyses."""
        with Session(self.engine) as db:
            jobs = list(db.scalars(select(AnalysisSession).where(
                AnalysisSession.recording_id == _sid(recording_id),
                AnalysisSession.lifecycle_status.in_(("FAILED", "COMPLETED")),
            ).order_by(AnalysisSession.created_at.desc()).limit(2)))
            if len(jobs) != 2 or any(j.lifecycle_status != "FAILED" for j in jobs):
                return None
            latest, previous = (job.snapshot or {} for job in jobs)
            stop = latest.get("decoded_source_end_seconds")
            if (stop is not None and stop == previous.get("decoded_source_end_seconds")
                    and latest.get("failure_stage") == previous.get("failure_stage") == "recording_decode"):
                return f"This recording repeatedly stops decoding at {stop:.2f}s. Use a repaired copy or a clearly labeled readable excerpt."
        return None

    def analysis_snapshot(self, session_id: str) -> dict | None:
        with Session(self.engine) as db:
            row = db.scalar(select(AnalysisSession).where(AnalysisSession.id == _sid(session_id)))
            return dict(row.snapshot) if row and row.snapshot else None

    def analysis_recording_id(self, session_id: str) -> str | None:
        with self.engine.connect() as conn:
            recording_id = conn.scalar(select(AnalysisSession.recording_id).where(AnalysisSession.id == _sid(session_id)))
            return recording_id.hex if recording_id else None

    def list_analyses(self, limit: int = 200, offset: int = 0, search: str | None = None) -> list[dict]:
        rows, _ = self.list_analyses_paged(limit=limit, offset=offset, search=search)
        return rows

    def list_analyses_paged(
        self, limit: int = 200, offset: int = 0, search: str | None = None, *, root: Path = ROOT,
    ) -> tuple[list[dict], int]:
        from sqlalchemy import func
        limit = max(1, min(int(limit), 1000))
        offset = max(0, int(offset))
        term = (search or "").strip()
        inventory = load_inventory(root)
        outputs = root / "private-data/outputs"
        with Session(self.engine) as db:
            stmt = select(AnalysisSession).outerjoin(Recording, AnalysisSession.recording_id == Recording.id)
            if term:
                label_ids = [uuid.UUID(key) for key, entry in inventory.items()
                             if term.casefold() in str(entry.get("recording_filename") or "").casefold()]
                pattern = f"%{term}%"
                stmt = stmt.where(or_(
                    Recording.original_filename.ilike(pattern),
                    AnalysisSession.snapshot["sanitized_url"].astext.ilike(pattern),
                    cast(AnalysisSession.id, String).ilike(pattern),
                    AnalysisSession.id.in_(label_ids),
                ))
            total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
            rows = list(db.scalars(stmt.order_by(AnalysisSession.created_at.desc(), AnalysisSession.id.desc())
                                   .offset(offset).limit(limit)))
            rec_ids = {r.recording_id for r in rows if r.recording_id is not None}
            rec_map = {}
            if rec_ids:
                for rec in db.scalars(select(Recording).where(Recording.id.in_(rec_ids))):
                    rec_map[rec.id] = rec
            out = []
            for row in rows:
                snap = row.snapshot or {}
                rec = rec_map.get(row.recording_id)
                out_dir = archive_folder(outputs, str(row.id))
                validation = snap.get("report_validation")
                archive = {}
                formats: list[str] = []
                integrity = None
                rep_ready = False
                if row.lifecycle_status == "COMPLETED":
                    formats = archived_formats(out_dir)
                    if snap.get("report_ready") and validation:
                        rep_ready = all(ext in formats for ext in FORMATS)
                        integrity = "valid" if rep_ready else "incomplete"
                    elif not snap.get("analysis_complete"):
                        archive = inventory.get(str(row.id)) or snap.get("archive_integrity") or {}
                        if formats or archive:
                            integrity = archive.get("status") or ("historical" if len(formats) == len(FORMATS) else "incomplete")
                mp4_ready = row.lifecycle_status == "COMPLETED" and (out_dir / "annotated.mp4").is_file()
                totals = snap.get("totals") or {}
                attributed = integrity in {"valid", "historical"}
                from .presence import incomplete_recorded_tail
                tail = incomplete_recorded_tail(snap) if row.lifecycle_status == "COMPLETED" else None
                out.append(dict(
                    id=str(row.id),
                    recording_id=str(row.recording_id) if row.recording_id else None,
                    recording_filename=(rec.original_filename if rec else archive.get("recording_filename")
                                        or snap.get("sanitized_url") or "Live stream"),
                    duration_seconds=(rec.duration_seconds if rec else snap.get("duration")),
                    present_seconds=totals.get("present", 0.) + totals.get("inferred", 0.) if attributed and totals else None,
                    presence_ratio=snap.get("presence_ratio") if attributed else None,
                    source_mode=snap.get("source_mode") or "recorded_neural",
                    standalone=bool(snap.get("standalone", row.lecture_occurrence_id is None)),
                    lecture_occurrence_id=str(row.lecture_occurrence_id) if row.lecture_occurrence_id else None,
                    lifecycle_status="INCOMPLETE" if tail is not None else row.lifecycle_status,
                    model_profile=row.model_profile,
                    analysis_progress=tail / snap["duration"] if tail is not None else row.analysis_progress,
                    report_ready=rep_ready,
                    report_available=bool(formats),
                    artifact_formats=formats,
                    report_integrity=integrity,
                    reanalysis_required=bool(archive.get("reanalysis_required", integrity == "incomplete" and not validation)),
                    annotated_mp4_ready=mp4_ready,
                    started_at=row.started_at.isoformat() if row.started_at else None,
                    completed_at=row.completed_at.isoformat() if row.completed_at else None,
                    error_message=row.error_message,
                    created_at=row.created_at.isoformat(),
                ))
            return out, total

    def recover_historical_reports(self, outputs_root: Path = Path("private-data/outputs")) -> dict[str, int]:
        """Idempotently index readable historical reports missing from PostgreSQL."""
        recovered = 0
        already_present = 0
        skipped = 0
        if not outputs_root.is_dir():
            return {"recovered": 0, "already_present": 0, "skipped": 0}
        with Session(self.engine) as db, db.begin():
            for child in sorted(outputs_root.iterdir()):
                if not child.is_dir() or child.is_symlink():
                    continue
                rep_path = child / "report.json"
                if not rep_path.is_file() or rep_path.is_symlink():
                    continue
                try:
                    sid = _sid(child.name)
                except ValueError:
                    skipped += 1
                    continue
                existing = db.scalar(select(AnalysisSession).where(AnalysisSession.id == sid))
                if existing is not None:
                    already_present += 1
                    continue
                try:
                    rep = json.loads(rep_path.read_text())
                    if not isinstance(rep, dict) or not isinstance(rep.get("recording"), dict):
                        raise ValueError("Invalid historical report metadata")
                except (OSError, ValueError):
                    skipped += 1
                    continue
                rec_info = rep.get("recording") or {}
                ds = rep.get("detection_summary") or {}
                dur = rec_info.get("duration")
                pres = ds.get("observed_role_seconds")
                ratio = (float(pres) / float(dur)) if (isinstance(dur, (int, float)) and dur > 0 and isinstance(pres, (int, float))) else None
                snap = {
                    "session_id": child.name,
                    "lifecycle": "COMPLETED",
                    "duration": dur,
                    "totals": {
                        "present": pres or 0.0,
                        "absent": ds.get("absent_seconds") or 0.0,
                        "unknown": ds.get("unknown_seconds") or 0.0,
                        "no_data": ds.get("no_data_seconds") or 0.0,
                    },
                    "presence_ratio": ratio,
                    "source_mode": rep.get("source_mode") or "recorded_neural",
                    "standalone": True,
                    "report_ready": False,
                    "recovered_from_disk": True,
                    "archive_integrity": assess_archive(child),
                    "sanitized_url": rec_info.get("filename") or f"Recovered ({str(sid)[:8]})",
                }
                row = AnalysisSession(
                    id=sid,
                    source_type="upload",
                    lifecycle_status="COMPLETED",
                    model_profile=rep.get("model_profile") or "hybrid_g",
                    analysis_progress=1.0,
                    snapshot=snap,
                )
                db.add(row)
                recovered += 1
        return {"recovered": recovered, "already_present": already_present, "skipped": skipped}

    def observations(self, session_id: str, *, start: float = 0, end: float | None = None, limit: int = 200, offset: int = 0, target: float | None = None, tolerance: float = .75, source_clock: bool = False) -> list[dict]:
        from sqlalchemy import and_, func
        stmt = select(Observation).where(Observation.analysis_session_id == _sid(session_id))
        if target is not None:
            stmt = stmt.where(Observation.source_timestamp_seconds.is_not(None),
                              func.abs(Observation.source_timestamp_seconds - target) <= tolerance)
            stmt = stmt.order_by(func.abs(Observation.source_timestamp_seconds - target)).limit(1)
        else:
            clock = Observation.source_timestamp_seconds if source_clock else Observation.elapsed_seconds
            stmt = stmt.where(clock >= start)
            if end is not None:
                stmt = stmt.where(clock <= end)
            stmt = stmt.order_by(clock, Observation.id).offset(max(0, offset)).limit(max(1, min(limit, 20000)))
        with Session(self.engine) as db:
            return [dict(seq=r.source_frame_index, elapsed=r.elapsed_seconds, source_video_seconds=r.source_timestamp_seconds,
                         frame_width=r.width, frame_height=r.height, teacher_present=r.teacher_present,
                         confidence=r.detector_confidence, confidence_percent=r.confidence_percent,
                         confidence_color=r.confidence_color, candidate_count=r.candidate_count,
                         role_confirmed=r.role_confirmed, observation_state=r.observation_state,
                         camera_health=r.camera_health, detections=r.detections or [],
                         observation=(r.heuristic_evidence or {}).get("observation")) for r in db.scalars(stmt)]

    def iter_observations(self, session_id: str, *, batch_size: int = 5000):
        offset = 0
        size = max(1, min(batch_size, 20000))
        while True:
            batch = self.observations(session_id, limit=size, offset=offset)
            if not batch:
                break
            yield batch
            if len(batch) < size:
                break
            offset += len(batch)

    def add_output(self, session_id: str, output_type: str, path: Path) -> None:
        checksum = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        from sqlalchemy.orm import Session
        with Session(self.engine) as db, db.begin():
            db.add(AnalysisOutput(analysis_session_id=_sid(session_id), output_type=output_type,
                                  local_file_path=str(path), file_size_bytes=path.stat().st_size if path.is_file() else 0,
                                  checksum_sha256=checksum))

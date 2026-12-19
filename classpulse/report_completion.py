"""Validate, publish and recover one durable analysis report."""
from __future__ import annotations

import csv
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from math import isclose, isfinite
import os
from pathlib import Path
import re
import tempfile
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pypdf import PdfReader

from .pipeline_errors import PipelineFailure, failure_stage, log_failure, persist, public_error
from .presence import SUPPORTED, State, interval_totals, official_seconds, project_intervals, project_observation
from .repositories import AnalysisIdentity, StudioRepository, ValidatedOutput

if TYPE_CHECKING:
    from .progressive import PreviewChannel

ARTIFACTS = {"report.json": "report_json", "observations.csv": "observations_csv", "report.pdf": "report_pdf"}
VALIDATION_VERSION = 1


def output_folder(root: Path, identifier: str) -> Path:
    UUID(identifier)
    base = root.resolve() / "private-data" / "outputs"
    folder = base / identifier
    if base.resolve() != base or folder.is_symlink():
        raise ValueError("Unsafe report directory")
    return folder


def _file_output(folder: Path, name: str, kind: str) -> ValidatedOutput:
    path = folder / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Report artifact is missing or unsafe: {name}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return ValidatedOutput(kind, path, path.stat().st_size, digest)


@contextmanager
def report_lock(root: Path, identifier: str) -> Iterator[Path]:
    folder = output_folder(root, identifier)
    folder.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(folder.parent / f".{UUID(identifier)}.report.lock",
                         os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield output_folder(root, identifier)
    finally:
        os.close(descriptor)


def _matches(actual: object, expected: float) -> bool:
    return isinstance(actual, (int, float)) and isfinite(actual) and isclose(actual, expected, abs_tol=1e-6)


def _validate_source(snapshot: dict[str, Any], identity: AnalysisIdentity, count: int) -> None:
    recorded = identity.source_type == "upload" or snapshot.get("source_mode") == "recorded_neural"
    if recorded:
        source_id = snapshot.get("source_id")
        if not identity.recording_id or not source_id or UUID(source_id).hex != identity.recording_id:
            raise ValueError("Recorded analysis is missing its recording relationship")
        if not count:
            raise ValueError("Recorded observations are empty or incompletely persisted")
    elif identity.source_type not in {"live_feed", "webcam"}:
        raise ValueError("Unknown report source type")
    context = snapshot.get("lecture_context")
    if context:
        if (UUID(context["occurrence_id"]) != identity.occurrence_id
                or UUID(context["classroom_id"]) != identity.classroom_id):
            raise ValueError("Analysis lecture context differs from its database association")
        if identity.recording_offset_seconds is not None and not _matches(
            context.get("recording_offset_seconds"), identity.recording_offset_seconds,
        ):
            raise ValueError("Analysis recording offset differs from its registered value")
    elif identity.occurrence_id is not None:
        raise ValueError("Analysis is missing its linked lecture context")
    expected = snapshot.get("expected_observation_count", snapshot.get("detection_history_count", count))
    if count != expected:
        raise ValueError("Persisted observation count does not match completed analysis")
    configuration = snapshot.get("performance", {}).get("configuration") or {}
    if configuration.get("profile") not in (None, identity.model_profile):
        raise ValueError("Analysis model profile does not match the registered session")


def validate_artifacts(
    folder: Path, identifier: str, snapshot: dict[str, Any], identity: AnalysisIdentity, count: int,
) -> tuple[dict[str, Any], list[ValidatedOutput]]:
    """Validate the written bytes against committed analysis inputs."""
    _validate_source(snapshot, identity, count)
    outputs = [_file_output(folder, name, kind) for name, kind in ARTIFACTS.items()]
    report = json.loads((folder / "report.json").read_text())
    source_mode = snapshot.get("source_mode", "recorded_neural")
    recording = report["recording"]
    if (report["session_id"] != identifier or report["recording_id"] != identity.recording_id
            or report["source_mode"] != source_mode or report["model_profile"] != identity.model_profile
            or report["lecture_context"] != snapshot.get("lecture_context")):
        raise ValueError("Report session, source, model profile or lecture association is incorrect")
    expected_name = (identity.recording_name or (
        snapshot.get("sanitized_url") or "Live RTSP stream (not recorded)"
        if source_mode == "live_feed" else "Live webcam (not recorded)"
    ))
    if recording["filename"] != expected_name or report.get("source_metadata") != snapshot.get("source_metadata"):
        raise ValueError("Report recording metadata is incorrect")
    if identity.recording_metadata and any(recording.get(key) != value
                                           for key, value in identity.recording_metadata.items()):
        raise ValueError("Report recording metadata differs from the registered media")
    model = report["model"]
    performance = snapshot.get("performance") or {}
    if (model["sha256"] != snapshot.get("model_sha256") or model["version"] != snapshot.get("model_version")
            or model["configuration"] != performance.get("configuration")):
        raise ValueError("Report model configuration is incorrect")

    duration = float(snapshot.get("duration") or 0)
    if not isfinite(duration) or duration < 0 or not _matches(report["duration_seconds"], duration):
        raise ValueError("Report duration does not match the analysis")
    timeline = report["timeline"]
    cursor = 0.
    for span in timeline:
        start, end = float(span["start"]), float(span["end"])
        if not _matches(start, cursor) or not isfinite(end) or end <= start or end > duration + 1e-6:
            raise ValueError("Report timeline is not contiguous")
        State(span["state"])
        cursor = end
    if not _matches(cursor, duration):
        raise ValueError("Report timeline does not cover the complete duration")
    ledger = snapshot.get("presence_ledger")
    if ledger is not None and timeline != project_intervals(ledger["intervals"], duration):
        raise ValueError("Report timeline differs from the persisted interval ledger")
    totals = interval_totals(timeline)
    summary = report["detection_summary"]
    if (summary["analyzed_frames"] != count or len(report["observations"]) != min(20000, count)
            or report["observations_truncated"] != (count > 20000)
            or not _matches(summary["observed_role_seconds"], official_seconds(totals))):
        raise ValueError("JSON observation count or total presence is incorrect")
    for state, display_key, seconds in (
        ("present", "confirmed_present_seconds", totals["present"]),
        ("inferred", "inferred_seconds", totals["inferred"]),
        ("absent", "absent_seconds", totals["absent"]),
        ("unknown", "unknown_seconds", totals["unknown"]),
        ("no_data", "no_data_seconds", totals["no_data"]),
    ):
        if not _matches(report["presence_totals"][state], seconds) or not _matches(summary[display_key], seconds):
            raise ValueError("JSON presence totals do not reconcile")
    coverage = (duration - totals["no_data"]) / duration if duration else 0.
    if not _matches(summary["coverage_ratio"], coverage):
        raise ValueError("JSON monitoring coverage is incorrect")
    if count == 0 and (summary["valid_observations"] != 0 or not _matches(totals["no_data"], duration)):
        raise ValueError("A live report with no observations must describe missing footage")
    with (folder / "observations.csv").open(newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"seq", "elapsed", "source_video_seconds", "observation_state"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("Observation CSV has an invalid header")
        csv_count = 0
        valid = supported = uncertain = 0
        observations = (row for batch in StudioRepository().iter_observations(identifier) for row in batch)
        for row, persisted in zip(reader, observations, strict=True):
            state = State(row["observation_state"])
            expected = project_observation(persisted, timeline if ledger is not None else None)
            if (row["seq"] != str(expected["seq"]) or row["observation_state"] != expected["observation_state"]
                    or not _matches(float(row["elapsed"]), expected["elapsed"])
                    or (row["source_video_seconds"] or None) != (
                        str(expected["source_video_seconds"]) if expected["source_video_seconds"] is not None else None)):
                raise ValueError("Observation CSV disagrees with the persisted observations")
            if csv_count < len(report["observations"]) and report["observations"][csv_count] != expected:
                raise ValueError("JSON observations disagree with PostgreSQL")
            csv_count += 1
            valid += state != State.NO_DATA
            supported += state in SUPPORTED
            uncertain += state == State.UNKNOWN
        if (csv_count != count or valid != summary["valid_observations"]
                or supported != summary["supported_role_observations"]
                or uncertain != summary["uncertain_observations"]):
            raise ValueError("Observation CSV count does not match PostgreSQL")
        if identity.source_type == "upload" and not valid:
            raise ValueError("Recorded analysis has no usable observations")
    with (folder / "report.pdf").open("rb") as stream:
        pdf = PdfReader(stream, strict=True)
        if not pdf.pages:
            raise ValueError("Report PDF has no readable pages")
        pages = []
        for page in pdf.pages:
            content = page.get_contents()
            if content is None or not content.get_data():
                raise ValueError("Report PDF contains an unreadable page")
            pages.append(page.extract_text())
        # PDF text extraction can emit either spaces or line breaks between table cells.
        text = " ".join(" ".join(pages).split())
        for label, seconds in (("Direct Presence", totals["present"]), ("Tracking Supported", totals["inferred"]),
                               ("Confirmed Absence", totals["absent"]), ("Uncertain", totals["unknown"]),
                               ("No Data", totals["no_data"])):
            if f"{label} {seconds:.1f}s" not in text:
                raise ValueError(f"Report PDF does not reconcile {label.lower()}")
        presence_ratio = official_seconds(totals) / duration if duration else 0.
        if (f"Monitoring Coverage {coverage * 100:.1f}%" not in text
                or f"Supported Presence {official_seconds(totals):.1f}s ({presence_ratio * 100:.1f}%)" not in text):
            raise ValueError("Report PDF presence ratio or coverage is incorrect")
    for item in report.get("evidence", []):
        name = item.get("path")
        if not isinstance(name, str) or not re.fullmatch(r"evidence-[0-9]+\.jpg", name):
            raise ValueError("Invalid evidence artifact name")
        outputs.append(_file_output(folder, name, "report_evidence"))
    return report, outputs


def artifact_verified(folder: Path, name: str, snapshot: dict[str, Any]) -> bool:
    expected = (snapshot.get("report_validation") or {}).get("artifacts", {}).get(name)
    if not expected:
        return False
    try:
        output = _file_output(folder, name, ARTIFACTS.get(name, "report_evidence"))
    except (OSError, ValueError):
        return False
    return output.sha256 == expected.get("sha256") and output.size == expected.get("bytes")


def _final_summary(snapshot: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    ds = report["detection_summary"]
    duration = report["duration_seconds"]
    presence = ds["observed_role_seconds"]
    ratio = presence / duration if duration else 0.
    completed = report["generated_at"]
    reports = [item for item in snapshot.get("reports") or [] if item.get("type") != "Final lecture summary"]
    punctuality = report.get("lecture_punctuality") or {}
    first_seen = snapshot.get("first_seen")
    upper_ratio = ds["role_duration_bounds_seconds"][1] / duration if duration else 0.
    reports.append(dict(
        type="Final lecture summary", generated_at=completed, event_at=duration, duration=duration,
        confirmed_at=duration, duration_minutes=round(duration / 60., 2),
        present_seconds=presence, present_minutes=round(presence / 60., 2), presence_ratio=ratio,
        presence_percent=round(100. * ratio, 2), upper_ratio=upper_ratio, totals=report["presence_totals"],
        estimated_presence_ratio=ratio, first_seen=first_seen, actual_start=first_seen,
        arrival_basis=snapshot.get("arrival_basis"), status=punctuality.get("criterion_75_status"),
        start_status=punctuality.get("start_status"), end_status=punctuality.get("end_status"),
        criterion=punctuality.get("criterion_75_status"), observation_count=ds["analyzed_frames"],
    ))
    return dict(snapshot, reports=reports, totals=report["presence_totals"], presence_ratio=ratio,
                duration=duration, upper_ratio=upper_ratio, detection_history_count=ds["analyzed_frames"],
                final_summary_at=completed)


def complete_analysis_report(
    root: Path, identifier: str, channel: PreviewChannel | None = None, *,
    before_ready: Callable[[], None] | None = None,
    finish_source: Callable[[], None] | None = None,
    explicit_retry: bool = False,
) -> dict[str, Any]:
    """Stage reports, validate them, and commit readiness and the summary once."""
    from .analysis_report import generate_report

    with report_lock(root, identifier) as folder:
        repo = StudioRepository()
        snapshot = repo.analysis_snapshot(identifier)
        identity = repo.analysis_identity(identifier)
        if snapshot is None or identity is None:
            raise KeyError("Analysis session not found")
        identifier = snapshot.get("session_id") or identifier
        folder = output_folder(root, identifier)
        if snapshot.get("report_ready") and snapshot.get("report_validation"):
            if all(artifact_verified(folder, name, snapshot) for name in snapshot["report_validation"]["artifacts"]):
                return snapshot
            if not explicit_retry:
                raise PipelineFailure("report_integrity", "The validated report has changed; retry is required")
        if (snapshot.get("lifecycle") not in {"FINALIZING", "COMPLETED", "FAILED"}
                or not snapshot.get("analysis_complete")):
            raise PipelineFailure("report_incomplete", "Analysis has not finished")
        if snapshot.get("failure_stage") not in {None, "report_generation", "report_integrity", "report_registry"}:
            raise PipelineFailure("report_incomplete", "Analysis failed before producing complete observations")
        try:
            count = repo.observation_count(identifier)
            _validate_source(snapshot, identity, count)
            if finish_source:
                finish_source()
            elif snapshot.get("lecture_context") and snapshot.get("presence_ledger"):
                from .punctuality import LecturePunctualityEngine
                context = snapshot["lecture_context"]
                persist(lambda: LecturePunctualityEngine().sync_presence(
                    context["occurrence_id"], identifier, snapshot["presence_ledger"], snapshot["elapsed"],
                    offset=float(snapshot.get("schedule_offset_seconds", context.get("recording_offset_seconds", 0.))),
                    final=bool(snapshot.get("finalize_scheduled", identity.source_type == "upload")),
                ), session_id=identifier, stage="scheduled_punctuality")
            with tempfile.TemporaryDirectory(prefix=f".{UUID(identifier)}.staging-", dir=folder.parent) as staging:
                stage = Path(staging)
                generate_report(root, identifier, channel, destination=stage)
                report, artifacts = validate_artifacts(stage, identifier, snapshot, identity, count)
                folder.mkdir(exist_ok=True)
                published: list[ValidatedOutput] = []
                for output in artifacts:
                    target = folder / output.path.name
                    if target.is_symlink():
                        raise ValueError("Unsafe report artifact path")
                    os.replace(output.path, target)
                    published.append(ValidatedOutput(output.output_type, target, output.size, output.sha256))
                if before_ready:
                    before_ready()
                final = _final_summary(snapshot, report)
                if snapshot.get("analysis_mode") == "fast":
                    from .server import _render_annotated_mp4
                    _render_annotated_mp4(root, identifier, snapshot)
                    published.append(_file_output(folder, "annotated.mp4", "annotated_mp4"))
                    final.update(annotated_mp4_ready=True, annotated_mp4_status="ready")
                final.update(
                    lifecycle="COMPLETED", report_ready=True, report_status="ready",
                    report_integrity="valid", analysis_complete=True,
                    report_validation=dict(
                        version=VALIDATION_VERSION, validated_at=datetime.now(timezone.utc).isoformat(),
                        observation_count=count, monitoring_status="no_data" if not report["detection_summary"]["valid_observations"] else "observed",
                        artifacts={item.path.name: {"sha256": item.sha256, "bytes": item.size} for item in published},
                    ),
                )
                for key in ("error", "report_error", "failure_stage"):
                    final.pop(key, None)
                persist(lambda: repo.complete_report(final, published), session_id=identifier, stage="report_registry")
                return final
        except Exception as exc:
            stage_name = failure_stage(exc, "report_generation")
            log_failure(identifier, stage_name, exc)
            snapshot.update(lifecycle="FAILED", report_ready=False, report_status="failed",
                            report_error=public_error(exc), failure_stage=stage_name)
            persist(lambda: repo.save_snapshot(snapshot), session_id=identifier, stage="failed_status_persistence")
            raise PipelineFailure(stage_name, public_error(exc)) from exc

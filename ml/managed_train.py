"""Run a training command with per-experiment writer ownership and provenance.

This wrapper protects only commands launched through this module. Ultralytics'
direct CLI does not consult these locks.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pid_state(pid, host):
    if host != socket.gethostname() or not isinstance(pid, int) or pid <= 0:
        return "unknown"
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "dead"
    except (PermissionError, OSError):
        return "unknown"
    return "alive"


def _read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        return None


def _locked_error(lock_dir, directory):
    metadata = _read_json(lock_dir / "owner.json")
    if metadata is None:
        state = "metadata is missing or unreadable"
    else:
        state = f"owner pid {metadata.get('pid', '?')} on {metadata.get('host', '?')} is {_pid_state(metadata.get('pid'), metadata.get('host', ''))}"
    return RuntimeError(f"Experiment is locked ({state}): {directory}. Do not remove the lock based on age. Verify the recorded owner has exited, then follow the documented manual recovery procedure.")


def _file_sha256(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _git_head(repo_root: Path) -> str | None:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        return res.stdout.strip() or None if res.returncode == 0 else None
    except OSError:
        return None


def bind_command_to_directory(command: list[str], directory: Path, *, resume: bool = False, resume_checkpoint: Path | None = None) -> list[str]:
    """Bind target output and resume flags in child command strictly to locked directory."""
    directory = Path(directory).expanduser().resolve()
    bound = list(command)
    expected_project = str(directory.parent)
    expected_name = directory.name

    # Inspect and reject contradictory project/name/resume directives pointing outside locked dir.
    for token in bound:
        if token.startswith("project=") and Path(token.split("=", 1)[1]).expanduser().resolve() != directory.parent:
            raise RuntimeError(f"Command project target must match {expected_project}")
        if token.startswith("name=") and token.split("=", 1)[1] != expected_name:
            raise RuntimeError(f"Command run name must match {expected_name!r}")
        if token.startswith("model=") and resume and resume_checkpoint is not None:
            model_path = Path(token.split("=", 1)[1]).expanduser().resolve()
            if model_path != resume_checkpoint.resolve():
                raise RuntimeError(f"Resumed model must match {resume_checkpoint}")

    is_yolo_kv = any("=" in arg for arg in bound) or any("ultralytics" in arg or "yolo" in Path(arg).name for arg in bound[:3])
    if is_yolo_kv:
        if not any(t.startswith("project=") for t in bound):
            bound.append(f"project={expected_project}")
        if not any(t.startswith("name=") for t in bound):
            bound.append(f"name={expected_name}")
        if resume and resume_checkpoint is not None and not any(t.startswith("model=") for t in bound):
            bound.append(f"model={resume_checkpoint.resolve()}")
    return bound


@contextmanager
def experiment_lock(directory, experiment_id, resume=False, checkpoint=None, *, metadata=None):
    """Lock an experiment directory, record provenance, and release safely."""
    directory = Path(directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    lock_dir = directory / ".classpulse-training.lock"
    finalized = directory / ".classpulse-finalized.json"
    if lock_dir.exists():
        raise _locked_error(lock_dir, directory)
    if finalized.exists() and not resume:
        raise RuntimeError(f"Experiment directory is finalized: {directory}. Choose a new directory or explicitly resume from its checkpoint.")
    if resume:
        if not checkpoint:
            raise RuntimeError("Resume requires --resume-checkpoint with an existing checkpoint inside this experiment directory.")
        ckpt = Path(checkpoint).expanduser().resolve()
        if not ckpt.is_file() or not ckpt.is_relative_to(directory):
            raise RuntimeError(f"Resume checkpoint must exist inside {directory}: {ckpt}")
    else:
        ckpt = None
        if any(directory.iterdir()):
            raise RuntimeError(f"Experiment directory is not empty: {directory}. Choose a new directory; use --resume with an in-directory checkpoint to continue an existing run.")
    owner = {"experiment_id": experiment_id, "pid": os.getpid(), "host": socket.gethostname(),
             "created_at": _now(), "directory": str(directory)}
    try:
        lock_dir.mkdir()
    except FileExistsError:
        raise _locked_error(lock_dir, directory)
    provenance = directory / "provenance.jsonl"
    extra = dict(metadata or {})
    event = {**owner, "operation": "resume" if resume else "train", "checkpoint": str(ckpt) if ckpt else None, **extra}
    try:
        (lock_dir / "owner.json").write_text(json.dumps(owner, indent=2) + "\n")
        with provenance.open("a") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")
        yield directory
    except BaseException as exc:
        with provenance.open("a") as stream:
            stream.write(json.dumps({**event, "outcome": "exception", "error": repr(exc), "finished_at": _now()}, sort_keys=True) + "\n")
        raise
    else:
        with provenance.open("a") as stream:
            stream.write(json.dumps({**event, "outcome": "completed", "finished_at": _now()}, sort_keys=True) + "\n")
        finalized.write_text(json.dumps({"experiment_id": experiment_id, "finalized_at": _now(), **extra}, indent=2) + "\n")
    finally:
        # Only remove a lock whose owner file still identifies this process/run.
        current = _read_json(lock_dir / "owner.json")
        if current and current.get("pid") == owner["pid"] and current.get("created_at") == owner["created_at"]:
            (lock_dir / "owner.json").unlink(missing_ok=True)
            lock_dir.rmdir()
        elif not (lock_dir / "owner.json").exists():
            # We created the directory but failed before metadata was persisted.
            lock_dir.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--resume", action="store_true", help="Explicitly resume an existing run")
    parser.add_argument("--resume-checkpoint", type=Path)
    parser.add_argument("--data-yaml", type=Path, help="Optional dataset yaml to record SHA-256 provenance")
    parser.add_argument("--parent-checkpoint", type=Path, help="Optional starting checkpoint to record SHA-256 provenance")
    parser.add_argument("--seed", type=int, default=None, help="Optional training random seed for provenance")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Training command after --")
    args = parser.parse_args(argv)
    if not args.command or args.command[0] != "--" or len(args.command) == 1:
        parser.error("provide a command after --, for example: python -m ultralytics cfg=... ")
    raw_command = args.command[1:]
    if not args.resume and args.resume_checkpoint:
        parser.error("--resume-checkpoint requires explicit --resume")
    repo_root = Path(__file__).resolve().parents[1]
    try:
        bound_command = bind_command_to_directory(
            raw_command,
            args.directory,
            resume=args.resume,
            resume_checkpoint=args.resume_checkpoint,
        )
        metadata = {
            "command": bound_command,
            "seed": args.seed,
            "data_yaml": str(args.data_yaml.resolve()) if args.data_yaml else None,
            "dataset_sha256": _file_sha256(args.data_yaml),
            "parent_checkpoint": str((args.resume_checkpoint or args.parent_checkpoint).resolve())
            if (args.resume_checkpoint or args.parent_checkpoint)
            else None,
            "parent_checkpoint_sha256": _file_sha256(args.resume_checkpoint or args.parent_checkpoint),
            "git_commit": _git_head(repo_root),
            "python_version": sys.version.split()[0],
        }
        with experiment_lock(args.directory, args.experiment_id, args.resume, args.resume_checkpoint, metadata=metadata):
            result = subprocess.run(bound_command, cwd=repo_root, check=False)
            if result.returncode:
                raise subprocess.CalledProcessError(result.returncode, bound_command)
    except RuntimeError as exc:
        parser.exit(2, f"managed training refused: {exc}\n")
    except subprocess.CalledProcessError as exc:
        command = exc.cmd if isinstance(exc.cmd, str) else shlex.join(exc.cmd)
        parser.exit(exc.returncode, f"managed training command failed ({exc.returncode}): {command}\n")


if __name__ == "__main__":
    main()

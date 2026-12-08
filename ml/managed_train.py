"""Run a training command with per-experiment writer ownership and provenance.

This wrapper protects only commands launched through this module. Ultralytics'
direct CLI does not consult these locks.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess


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


@contextmanager
def experiment_lock(directory, experiment_id, resume=False, checkpoint=None):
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
    event = {**owner, "operation": "resume" if resume else "train", "checkpoint": str(ckpt) if ckpt else None}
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
        finalized.write_text(json.dumps({"experiment_id": experiment_id, "finalized_at": _now()}, indent=2) + "\n")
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
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Training command after --")
    args = parser.parse_args(argv)
    if not args.command or args.command[0] != "--" or len(args.command) == 1:
        parser.error("provide a command after --, for example: python -m ultralytics cfg=... ")
    command = args.command[1:]
    if not args.resume and args.resume_checkpoint:
        parser.error("--resume-checkpoint requires explicit --resume")
    try:
        with experiment_lock(args.directory, args.experiment_id, args.resume, args.resume_checkpoint):
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], check=False)
            if result.returncode:
                raise subprocess.CalledProcessError(result.returncode, command)
    except RuntimeError as exc:
        parser.exit(2, f"managed training refused: {exc}\n")
    except subprocess.CalledProcessError as exc:
        parser.exit(exc.returncode, f"managed training command failed ({exc.returncode}): {shlex.join(command)}\n")


if __name__ == "__main__":
    main()

"""Replay published monitor states with their contemporaneous report revisions."""
from pathlib import Path
from tempfile import TemporaryDirectory

from .monitor import scripted_session


def playback(source: str) -> dict:
    checkpoints = []
    with TemporaryDirectory(prefix="classpulse-guide-") as directory:
        def capture(snapshot):
            rows = session.ledger.current(session.id)
            checkpoints.append({
                "snapshot": snapshot,
                "revisions": {row["report_id"]: row["revision"] for row in rows},
            })

        session, frames = scripted_session(Path(directory), source, "Demonstration classroom", capture)
        session.run(frames)
        histories = {row["report_id"]: session.ledger.history(row["report_id"])
                     for row in session.ledger.current(session.id)}
        return dict(checkpoints=checkpoints, histories=histories, events=session.ledger.events(session.id))

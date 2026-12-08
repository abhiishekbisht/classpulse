"""Run the Package A HTTP acceptance gate with a private, generated-only library."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import time
from unittest.mock import patch

import httpx
import uvicorn

from classpulse import server
from classpulse.ledger import Ledger
from classpulse.monitor import Monitor
from classpulse.recordings import RecordingCatalog

E02 = "2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515"


def verify(client, catalog, device):
    fixture = catalog.generate_blank()
    source = fixture["id"]
    url = "/api/recordings/" + source
    client.post(url + "/validate").raise_for_status()
    validated = client.get(url).json()
    assert validated["can_analyze"] and validated["can_play"]
    media = client.get(url + "/media")
    media.raise_for_status()
    assert hashlib.sha256(media.content).hexdigest() == fixture["checksum"]
    part = client.get(url + "/media", headers={"Range": "bytes=16-95"})
    assert part.status_code == 206 and part.content == media.content[16:96]
    occurrence = dict(lecture_id="generated-lecture", date="2026-12-08", timezone="Asia/Kolkata",
                      room="Fixture room", period="1", teacher="Fixture assignment", start="09:00",
                      end="09:30", source=source, capture_offset_seconds=15)
    client.put("/api/timetable", json=[occurrence]).raise_for_status()
    start = client.post("/api/monitor", json=dict(recording_id=source, occurrence_id=occurrence["lecture_id"],
                                                   device=device))
    start.raise_for_status()
    assert start.status_code == 202
    ident = start.json()["session_id"]
    running_frames = []
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        snapshot = client.get("/api/monitor").raise_for_status().json()
        assert snapshot["session_id"] == ident
        frames = snapshot.get("performance", {}).get("frames_processed", 0)
        if snapshot["lifecycle"] == "RUNNING" and frames:
            running_frames.append((frames, snapshot["elapsed"]))
        if snapshot["lifecycle"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(.003)
    assert snapshot["lifecycle"] == "COMPLETED", snapshot.get("error", snapshot["lifecycle"])
    assert snapshot["model_sha256"] == E02 and snapshot["source_mode"] == "recorded_neural"
    perf = snapshot["performance"]
    assert perf["actual_device"].split(":")[0] == device and perf["frames_processed"] == 4
    assert snapshot["duration"] == 1800 and snapshot["totals"]["no_data"] == 1798
    assert running_frames, "No running frame update observed by the HTTP client"
    records = client.get(f"/api/monitor/{ident}/reports").raise_for_status().json()["reports"]
    summary, = [r for r in records if r["report"]["type"] == "Final lecture summary"]
    assert summary["report"]["duration"] == 1800 and summary["lecture_id"] == occurrence["lecture_id"]
    history = client.get(f'/api/reports/{summary["report_id"]}/history').raise_for_status().json()
    assert history[-1]["report"] == summary["report"]
    return dict(start_http=start.status_code, media_http=media.status_code, partial_http=part.status_code,
                model=snapshot["model_version"], actual_device=perf["actual_device"], session_id=ident,
                sampled_frames=perf["frames_processed"], observed_running_frames=sorted(set(running_frames)),
                scheduled_seconds=snapshot["duration"], totals=snapshot["totals"],
                persisted_report_type=summary["report"]["type"], phase=snapshot["lifecycle"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["mps", "cpu"], default="mps")
    args = parser.parse_args()
    root = server.ROOT
    with tempfile.TemporaryDirectory(prefix=".classpulse-gate-a-", dir=root) as tmp:
        project = Path(tmp)
        for name in ("configs", "web"):
            shutil.copytree(root / name, project / name)
        checkpoint = Path(json.loads((project / "configs/selected-model.json").read_text())["checkpoint"])
        (project / checkpoint).parent.mkdir(parents=True)
        shutil.copyfile(root / checkpoint, project / checkpoint)
        catalog = RecordingCatalog(project)
        with (patch.object(server, "ROOT", project), patch.object(server, "monitor", Monitor(project)),
              patch.object(server, "ledger", Ledger(catalog.runtime / "reports.sqlite3")),
              patch.dict(os.environ, YOLO_OFFLINE="true", YOLO_CONFIG_DIR=str(project / "yolo"),
                         MPLCONFIGDIR=str(project / "mpl")), socket.socket() as sock):
            sock.bind(("127.0.0.1", 0))
            runner = uvicorn.Server(uvicorn.Config(server.app, log_level="error"))
            thread = threading.Thread(target=runner.run, kwargs={"sockets": [sock]})
            thread.start()
            try:
                deadline = time.monotonic() + 15
                while not runner.started:
                    if not thread.is_alive() or time.monotonic() > deadline:
                        raise RuntimeError("The local verification server failed to start.")
                    time.sleep(.01)
                with httpx.Client(base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", trust_env=False) as client:
                    print(json.dumps(verify(client, catalog, args.device), indent=2))
            finally:
                runner.should_exit = True
                thread.join()


if __name__ == "__main__":
    main()

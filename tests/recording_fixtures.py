"""Controlled video source for decoder and CLI regression tests."""
from classpulse.occurrences import save_rows
from classpulse.recordings import RecordingCatalog


def scheduled_fixture(root, end="09:30", offset=0):
    catalog = RecordingCatalog(root)
    ident = catalog.generate_blank()["id"]
    catalog.validate(ident)
    occurrence = dict(lecture_id="fixture-slot", room="Generated room", classroom_id="R",
                      period="1", date="2026-12-08", timezone="Asia/Kolkata",
                      start="09:00", end=end, teacher="Fixture", subject="Fixture",
                      source=ident, monitoring_mode="recorded_neural", capture_offset_seconds=offset)
    save_rows(root, [occurrence])
    return catalog, ident, occurrence

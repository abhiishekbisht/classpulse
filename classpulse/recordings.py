"""Private, metadata-only recording catalog. Media stays locked pending review."""
import hashlib
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

EXTENSIONS = {'.mp4', '.mov', '.avi', '.mkv'}

class RecordingCatalog:
    def __init__(self, root, runtime=None):
        self.root = Path(root).resolve()
        self.runtime = Path(runtime or self.root / 'private-data' / 'runtime')
        self.roots = [self.root / x for x in ('recording', 'recordings', 'private-data/recording', 'private-data/recordings')]
        self.uploads = self.root / 'private-data' / 'recordings' / 'uploads'
        self.db = self.runtime / 'recordings.sqlite3'

    def connect(self):
        self.runtime.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db)
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS recordings (id TEXT PRIMARY KEY, path TEXT UNIQUE, name TEXT, size INTEGER, checksum TEXT, source TEXT, created TEXT)')
        return db

    @staticmethod
    def public(row):
        return dict(id=row['id'], filename=row['name'], display_name=row['name'], size=row['size'],
                    checksum=row['checksum'], source_category=row['source'], discovered_at=row['created'],
                    authorization_status='pending', processing_status='blocked', recording_type='unknown',
                    duration=None, resolution=None, frame_rate=None, validation='not inspected; authorization required')

    def add(self, path, source, checksum=None):
        path = Path(path)
        with self.connect() as db:
            old = db.execute('SELECT * FROM recordings WHERE path=?', (str(path),)).fetchone()
            if old:
                return self.public(old), False
            if checksum:
                old = db.execute('SELECT * FROM recordings WHERE checksum=? AND source=?', (checksum, source)).fetchone()
                if old:
                    return self.public(old), True
            ident = uuid.uuid4().hex
            db.execute('INSERT INTO recordings VALUES (?,?,?,?,?,?,?)', (ident, str(path), path.name, path.stat().st_size, checksum, source, datetime.now(timezone.utc).isoformat()))
            return self.public(db.execute('SELECT * FROM recordings WHERE id=?', (ident,)).fetchone()), False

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
            return [self.public(row) for row in db.execute('SELECT * FROM recordings ORDER BY created DESC')]

    def get(self, ident):
        with self.connect() as db:
            row = db.execute('SELECT * FROM recordings WHERE id=?', (ident,)).fetchone()
            return self.public(row) if row else None

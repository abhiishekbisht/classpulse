"""Centralized application settings, model defaults, and storage limits."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "ClassPulse"
APP_VERSION = "1.0.0"

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_PROFILE = "hybrid_g"
DEFAULT_IMAGE_SIZE = 640
DEFAULT_SAMPLING_FPS = 5

MAX_RECORDING_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MAX_BYTES", str(2 * 1024**3)))
MIN_FREE_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MIN_FREE_BYTES", str(10 * 1024**3)))
MAX_CONCURRENT_UPLOADS = int(os.environ.get("CLASSPULSE_MAX_CONCURRENT_UPLOADS", "2"))

ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]", "testserver"]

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
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}

PRODUCTION_MODE = os.environ.get("CLASSPULSE_ENV", "development").lower() == "production"
DEMO_MODE = os.environ.get("CLASSPULSE_DEMO_MODE", "0").strip() == "1" and not PRODUCTION_MODE
DEV_HTTP_COOKIES = (
    os.environ.get("CLASSPULSE_DEV_HTTP_COOKIES", "0" if PRODUCTION_MODE else "1") == "1"
)
SESSION_COOKIE_NAME = "classpulse_session"
CSRF_COOKIE_NAME = "classpulse_csrf"
SESSION_IDLE_MINUTES = int(os.environ.get("CLASSPULSE_SESSION_IDLE_MINUTES", "30"))
SESSION_ABSOLUTE_HOURS = int(os.environ.get("CLASSPULSE_SESSION_ABSOLUTE_HOURS", "8"))
RECENT_AUTH_MINUTES = int(os.environ.get("CLASSPULSE_RECENT_AUTH_MINUTES", "15"))

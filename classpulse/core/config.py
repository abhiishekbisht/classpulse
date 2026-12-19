"""Centralized application settings, model defaults, and storage limits."""
from __future__ import annotations

import os
from pathlib import Path
import re
from typing import TypedDict
from urllib.parse import urlparse

APP_NAME = "ClassPulse"
APP_VERSION = "1.0.0"

ROOT = Path(__file__).resolve().parents[2]


def _load_env() -> None:
    path = ROOT / ".env"
    if path.is_file():
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env()

DEFAULT_PROFILE = "hybrid_g"
DEFAULT_RECORDED_PROFILE = "hybrid_g3"
DEFAULT_IMAGE_SIZE = 640
DEFAULT_SAMPLING_FPS = 5

MAX_RECORDING_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MAX_BYTES", str(2 * 1024**3)))
MIN_FREE_BYTES = int(os.environ.get("CLASSPULSE_UPLOAD_MIN_FREE_BYTES", str(10 * 1024**3)))
MAX_CONCURRENT_UPLOADS = int(os.environ.get("CLASSPULSE_MAX_CONCURRENT_UPLOADS", "2"))

PRODUCTION_MODE = os.environ.get("CLASSPULSE_ENV", "development").lower() == "production"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
if not PRODUCTION_MODE:
    ALLOWED_HOSTS.append("testserver")


def validate_public_origin(value: str) -> str:
    if not re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]+)?", value):
        raise ValueError("CLASSPULSE_PUBLIC_ORIGIN must be a lowercase HTTPS origin with no path.")
    parsed = urlparse(value)
    if not parsed.hostname or parsed.port == 0:
        raise ValueError("CLASSPULSE_PUBLIC_ORIGIN must be a lowercase HTTPS origin with no path.")
    return value


PUBLIC_ORIGIN = os.environ.get("CLASSPULSE_PUBLIC_ORIGIN", "").strip()
if PUBLIC_ORIGIN:
    validate_public_origin(PUBLIC_ORIGIN)
    ALLOWED_HOSTS.append(urlparse(PUBLIC_ORIGIN).netloc.split(":", 1)[0])

DEMO_MODE = os.environ.get("CLASSPULSE_DEMO_MODE", "0").strip() == "1" and not PRODUCTION_MODE
DEV_HTTP_COOKIES = not PRODUCTION_MODE and os.environ.get("CLASSPULSE_DEV_HTTP_COOKIES", "1") == "1"
SESSION_COOKIE_NAME = "classpulse_session"
CSRF_COOKIE_NAME = "classpulse_csrf"
SESSION_IDLE_MINUTES = int(os.environ.get("CLASSPULSE_SESSION_IDLE_MINUTES", "30"))
SESSION_ABSOLUTE_HOURS = int(os.environ.get("CLASSPULSE_SESSION_ABSOLUTE_HOURS", "8"))
RECENT_AUTH_MINUTES = int(os.environ.get("CLASSPULSE_RECENT_AUTH_MINUTES", "15"))

CLASSPULSE_CONFIG_PATH = ROOT / "configs" / "classpulse.yaml"

DEFAULT_CLASSPULSE_CONFIG: dict[str, dict[str, float]] = {
    "presence": {
        "teacher_present_conf": 0.50,
        "arrival_confirm_sec": 10.0,
        "departure_confirm_sec": 120.0,
        "role_release_sec": 5.0,
        "no_data_after_sec": 60.0,
    },
    "punctuality": {
        "on_time_grace_min": 5.0,
        "not_attended_after_min": 15.0,
        "early_end_cutoff_min": 5.0,
        "presence_criterion": 0.75,
    },
}

class ConfidenceTier(TypedDict):
    min: float
    hex: str
    bgr: tuple[int, int, int]
    name: str
    label: str


TEACHER_TIERS: list[ConfidenceTier] = [
    {"min": 0.90, "hex": "#1f9d55", "bgr": (85, 157, 31), "label": "High (>=90%)", "name": "green"},
    {"min": 0.70, "hex": "#f2b01e", "bgr": (30, 176, 242), "label": "Medium (70-89%)", "name": "yellow"},
    {"min": 0.00, "hex": "#d62839", "bgr": (57, 40, 214), "label": "Low (<70%)", "name": "red"},
]
SECONDARY_HEX = "#8a94a6"
SECONDARY_BGR = (166, 148, 138)


def load_classpulse_config(path: Path | None = None) -> dict[str, dict[str, float]]:
    """Load presence and punctuality tunables from YAML, merged with safe defaults."""
    cfg = {
        "presence": dict(DEFAULT_CLASSPULSE_CONFIG["presence"]),
        "punctuality": dict(DEFAULT_CLASSPULSE_CONFIG["punctuality"]),
    }
    target = path or CLASSPULSE_CONFIG_PATH
    if target.exists():
        try:
            import yaml

            raw = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                for section in ("presence", "punctuality"):
                    sec_val = raw.get(section)
                    if isinstance(sec_val, dict):
                        for k, v in sec_val.items():
                            if k in cfg[section] and v is not None:
                                cfg[section][k] = float(v)
        except Exception:
            pass
    if path is None:
        from ..monitoring_policy import MonitoringPolicy, policy_revisions

        revisions = policy_revisions(ROOT)
        if revisions:
            MonitoringPolicy.model_validate(revisions[-1]["policy"]).apply(cfg)
    return cfg


def teacher_tier(confidence: float | None) -> ConfidenceTier | None:
    """Return the official confidence tier dict for a 0..1 or 0..100 confidence score."""
    if confidence is None:
        return None
    score = float(confidence)
    if score > 1.0:
        score = score / 100.0
    for tier in TEACHER_TIERS:
        if score >= float(tier["min"]):
            return tier
    return TEACHER_TIERS[-1]

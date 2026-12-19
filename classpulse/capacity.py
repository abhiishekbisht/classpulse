"""Admission checks for the single inference slot shared by Studio and scheduling."""
import os

import psutil


class CapacityUnavailable(RuntimeError):
    pass


def admission_status() -> dict[str, int | bool]:
    production = os.environ.get("CLASSPULSE_ENV", "").lower() == "production"
    minimum = max(0, int(os.environ.get("CLASSPULSE_MONITOR_MIN_AVAILABLE_BYTES",
                                        str(512 * 1024**2 if production else 0))))
    slots = 0 if os.environ.get("CLASSPULSE_MAX_MONITORING_SESSIONS") == "0" else 1
    available = psutil.virtual_memory().available
    return {"max_sessions": slots, "available_bytes": available, "min_available_bytes": minimum,
            "admission_ready": bool(slots and available >= minimum)}


def require_capacity() -> None:
    if not admission_status()["admission_ready"]:
        raise CapacityUnavailable("Monitoring is paused or the host has insufficient available memory.")

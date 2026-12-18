"""Bounded retries and public errors for background analysis work."""
from collections.abc import Callable
import logging
import re
from time import sleep
from typing import TypeVar
from urllib.parse import unquote

from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

T = TypeVar("T")
logger = logging.getLogger("classpulse.pipeline")
_URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s<>\"']+", re.IGNORECASE)


class PipelineFailure(RuntimeError):
    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


def public_error(exc: Exception) -> str:
    # DB errors can contain raw queries and parameter values.
    if isinstance(exc, DBAPIError):
        return "Database operation failed"
    return _URL.sub("[redacted URL]", unquote(str(exc))).replace("\n", " ")[:320] or type(exc).__name__


def failure_stage(exc: Exception, default: str) -> str:
    return exc.stage if isinstance(exc, PipelineFailure) else default


def log_failure(session_id: str, stage: str, exc: Exception) -> None:
    # Exceptions from FFmpeg and database drivers can include private addresses.
    logger.error("analysis_failure session_id=%s stage=%s error_type=%s",
                 session_id, stage, type(exc).__name__)


def persist(operation: Callable[[], T], *, session_id: str, stage: str) -> T:
    """Retry idempotent operations only after transient storage failures."""
    for attempt in range(1, 4):
        try:
            return operation()
        except Exception as exc:
            transient = isinstance(exc, (OSError, OperationalError, InterfaceError))
            if isinstance(exc, DBAPIError):
                code = getattr(exc.orig, "sqlstate", None)
                transient = transient or code in {"40001", "40P01"}
            if not transient or attempt == 3:
                log_failure(session_id, stage, exc)
                raise PipelineFailure(stage, f"{stage.replace('_', ' ').capitalize()} failed") from exc
            logger.warning("analysis_retry session_id=%s stage=%s attempt=%s error_type=%s",
                           session_id, stage, attempt, type(exc).__name__)
            sleep(.05 * attempt)
    raise AssertionError("Persistence retry loop exhausted")

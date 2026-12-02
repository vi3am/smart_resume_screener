"""Structured logging, request-ID correlation context, and log formatters."""
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
import uuid

REQUEST_ID_HEADER = "X-Request-ID"
SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}\Z")

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def resolve_request_id(raw_header: str | None) -> str:
    """Return a validated caller request ID or generate a fresh UUID4 hex ID."""
    if isinstance(raw_header, str):
        candidate = raw_header.strip()
        if SAFE_REQUEST_ID_RE.fullmatch(candidate):
            return candidate
    return uuid.uuid4().hex


class RequestIdFilter(logging.Filter):
    """Attach the active request_id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = request_id_var.get()
        return True


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON without leaking extra user objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(*, json_logs: bool = False, level: int = logging.INFO) -> None:
    """Configure root logging handlers with request-ID filtering and optional JSON output."""
    root = logging.getLogger()
    root.setLevel(level)
    if not root.handlers:
        root.addHandler(logging.StreamHandler())

    for handler in root.handlers:
        if not any(isinstance(flt, RequestIdFilter) for flt in handler.filters):
            handler.addFilter(RequestIdFilter())
        if json_logs:
            handler.setFormatter(JsonLogFormatter())

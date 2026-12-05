"""Logging configuration: structured JSON logging and contextual request tracing."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

from app.core.config import settings

# Contextual tracing variables propagated across async task boundaries
request_id_ctx: ContextVar[str | None] = ContextVar("request_id_ctx", default=None)
user_id_ctx: ContextVar[str | None] = ContextVar("user_id_ctx", default=None)
client_ip_ctx: ContextVar[str | None] = ContextVar("client_ip_ctx", default=None)

_REDACT_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_REDACT_KV_RE = re.compile(
    r"((?:[a-z0-9_]*(?:key|token|secret|password|authorization|signature))\s*[=:]\s*[\"']?)([^\s,&\"']+)",
    re.IGNORECASE,
)


def redact_sensitive_text(value: str) -> str:
    """Redact common bearer tokens and secret/key query or log parameters."""
    redacted = _REDACT_BEARER_RE.sub(r"\1[REDACTED]", value)
    return _REDACT_KV_RE.sub(r"\1[REDACTED]", redacted)


class StructuredJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects with contextual metadata."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
            "request_id": request_id_ctx.get() or getattr(record, "request_id", None),
            "user_id": user_id_ctx.get() or getattr(record, "user_id", None),
            "client_ip": client_ip_ctx.get() or getattr(record, "client_ip", None),
        }

        if record.exc_info:
            log_entry["exception"] = redact_sensitive_text(
                self.formatException(record.exc_info)
            )

        return json.dumps(log_entry, default=str)


def setup_logging() -> None:
    """Initialize root logging based on configuration."""
    root_logger = logging.getLogger()
    root_logger.setLevel(settings.LOG_LEVEL)

    # Remove existing handlers to prevent duplicates
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    stream_handler = logging.StreamHandler(sys.stdout)

    use_json = (
        getattr(settings, "LOG_FORMAT", "text").lower() == "json"
        or getattr(settings, "ENVIRONMENT", "development") == "production"
    )

    if use_json:
        stream_handler.setFormatter(StructuredJsonFormatter())
    else:
        stream_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )

    root_logger.addHandler(stream_handler)

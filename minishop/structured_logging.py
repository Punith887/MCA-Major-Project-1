"""Dependency-free logging shared by MiniShop and the backend.

Only explicitly supplied structured fields are emitted. Exception messages,
traceback locals, HTTP headers, bodies and query strings are never captured.
"""
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import re
import stat
import time
from uuid import uuid4

request_id_context: ContextVar[str | None] = ContextVar("request_id", default=None)
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
SENSITIVE = re.compile(r"password|passwd|secret|token|api[_ -]?key|authorization|cookie|credential|payment|card|email", re.I)
FIELDS = {"event_id", "request_id", "trace_id", "method", "path", "status_code",
          "duration_ms", "error_category", "exception_type", "action", "scenario", "fault_id",
          "category", "incident_id", "sample_count", "anomalies_created", "incidents_created", "stream_id"}


def redact(value, depth=0):
    if depth > 4:
        return "[truncated]"
    if isinstance(value, dict):
        return {str(k)[:80]: "[REDACTED]" if SENSITIVE.search(str(k)) else redact(v, depth + 1)
                for k, v in list(value.items())[:32]}
    if isinstance(value, (list, tuple)):
        return [redact(v, depth + 1) for v in value[:32]]
    if isinstance(value, str):
        value = value[:4096]
        value = re.sub(r'''(?is)(["']?(?:password|passwd|secret|token|api[_ -]?key|authorization|cookie)["']?\s*[:=]\s*)(["'])(.*?)(?:\2|$)''',
                       r'\1"[REDACTED]"', value)
        value = re.sub(r"(?i)\bBearer\s+[^\s,;]+", "Bearer [REDACTED]", value)
        value = re.sub(r"(?i)\b(password|passwd|secret|token|api[_-]?key|authorization|cookie)\s*[=:]\s*[^\s,;]+",
                       r"\1=[REDACTED]", value)
        value = re.sub(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^\s/@]+:[^\s/@]+@", "[REDACTED]@", value)
        value = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[REDACTED]", value)
        value = re.sub(r"\bAIza[A-Za-z0-9_-]{20,}", "[REDACTED]", value)
        value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[REDACTED]", value)
        return value[:1024]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return "[unsupported]"


def classify_exception(exc):
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ConnectionError):
        return "connection_failure"
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return "timeout"
    if name in {"operationalerror", "interfaceerror", "disconnectionerror"}:
        return "database_failure"  # Classification, not a root-cause assertion.
    return "unhandled_exception"


class JsonFormatter(logging.Formatter):
    def __init__(self, service, environment):
        super().__init__()
        self.service, self.environment = service, environment

    def format(self, record):
        fields = getattr(record, "event_fields", {})
        data = {"timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                "service": self.service, "environment": self.environment,
                "level": record.levelname, "message": ("ASGI server event" if record.name.startswith("uvicorn") else redact(record.getMessage())),
                "event_id": uuid4().hex, "request_id": request_id_context.get()}
        data.update({k: redact(v) for k, v in fields.items() if k in FIELDS})
        # Cannot be overridden by event fields or caller headers.
        stream_id = os.getenv("LOG_STREAM_ID", "")
        data.pop("stream_id", None)
        if re.fullmatch(r"[a-f0-9]{32}", stream_id):
            data["stream_id"] = stream_id
        if record.exc_info and record.exc_info[1]:
            data.update(exception_type=type(record.exc_info[1]).__name__,
                        error_category=classify_exception(record.exc_info[1]))
        return json.dumps(data, ensure_ascii=True, allow_nan=False)


class QuietRotatingHandler(RotatingFileHandler):
    """A full/unwritable log volume must not break requests or print secrets."""
    def _open(self):
        import os

        def opener(path, flags):
            fd = os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o640)
            try:
                metadata = os.fstat(fd)
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                    raise OSError("Log destination must be a private regular file")
                if hasattr(os, "fchmod"):
                    os.fchmod(fd, 0o640)
                return fd
            except BaseException:
                os.close(fd)
                raise

        return open(
            self.baseFilename,
            self.mode,
            encoding=self.encoding,
            errors=self.errors,
            opener=opener,
        )

    def handleError(self, record):
        pass


def configure_logging(service, environment="development", filename=""):
    logger = logging.getLogger("aiops.events." + service)
    if not logger.handlers:
        handler = QuietRotatingHandler(filename, maxBytes=2 * 1024 * 1024, backupCount=2,
                                      encoding="utf-8") if filename else logging.StreamHandler()
        handler.setFormatter(JsonFormatter(service, environment))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def event(logger, level, message, **fields):
    logger.log(level, message, extra={"event_fields": fields})


def configure_server_logging(service, environment="development", filename=""):
    logger = configure_logging(service, environment, filename)
    # Request middleware replaces raw URL access logs. Error formatting omits
    # traceback text and exception messages, which may contain credentials.
    logging.getLogger("uvicorn.access").disabled = True
    server = logging.getLogger("uvicorn.error")
    server.handlers = list(logger.handlers)
    server.propagate = False


class RequestLoggingMiddleware:
    def __init__(self, app, service, environment="development", filename="", logger=None):
        self.app = app
        self.logger = logger or configure_logging(service, environment, filename)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # Generate identifiers locally; arbitrary caller IDs could carry secrets.
        request_id = uuid4().hex
        token = request_id_context.set(request_id)
        started, status, exception = time.perf_counter(), 500, None

        async def wrapped_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {**message, "headers": [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ] + [(b"x-request-id", request_id.encode())]}
            await send(message)

        try:
            await self.app(scope, receive, wrapped_send)
        except Exception as exc:
            exception = exc
            raise
        finally:
            route = getattr(scope.get("route"), "path", None)
            # No raw path fallback: unknown paths may contain credentials/PII.
            fields = {"request_id": request_id, "trace_id": request_id, "method": scope.get("method") if scope.get("method") in
                      {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"} else "OTHER",
                      "path": route or "[unmatched]", "status_code": status,
                      "duration_ms": round((time.perf_counter() - started) * 1000, 3)}
            if exception:
                fields.update(exception_type=type(exception).__name__, error_category=classify_exception(exception))
            elif status >= 500:
                fields["error_category"] = "http_failure"
            elif status in (401, 403):
                fields["error_category"] = "authentication_failure"
            level = logging.ERROR if exception or status >= 500 else logging.WARNING if status >= 400 else logging.INFO
            try:
                event(self.logger, level, "HTTP request completed", **fields)
            finally:
                request_id_context.reset(token)


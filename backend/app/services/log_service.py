"""Bounded Loki reader. Source authorization is performed before any network I/O."""
from datetime import datetime, timezone
import json
import re
import os
import stat
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import UserRole
from minishop.structured_logging import FIELDS, redact

MAX_RESULTS = 1000
MAX_BODY = 2 * 1024 * 1024
LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
QUERY_SLOTS = BoundedSemaphore(2)


class LogEvent(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    event_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    stream_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    service: Literal["backend", "minishop"]
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"] | None = None
    message: str = Field(max_length=1024)
    request_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    trace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "OTHER"] | None = None
    path: str | None = Field(default=None, max_length=256)
    status_code: int | None = Field(default=None, ge=100, le=599)
    duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    error_category: Literal["timeout", "connection_failure", "database_failure", "unhandled_exception", "http_failure", "authentication_failure"] | None = None
    exception_type: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_.]{0,79}$")
    action: str | None = Field(default=None, max_length=80)
    category: Literal["minishop", "backend", "authentication", "ml_engine", "incident_management"] | None = None
    incident_id: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")
    sample_count: int | None = Field(default=None, ge=0, le=100000)
    anomalies_created: int | None = Field(default=None, ge=0, le=100000)
    incidents_created: int | None = Field(default=None, ge=0, le=100000)
    scenario: str | None = Field(default=None, max_length=80)
    fault_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{24}$")


def source_bindings(settings):
    if not settings.log_source_resources_file:
        return settings.log_source_resources
    try:
        # Authoritative operator-owned file, reloaded without recreating the
        # backend container whose runtime is itself one of the bindings.
        with open(settings.log_source_resources_file, "rb") as source:
            raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError("Oversized binding")
        values = json.loads(raw)
        if not isinstance(values, dict) or not set(values).issubset({"backend", "minishop"}):
            raise ValueError("Invalid binding")
        return {key: UUID(value) for key, value in values.items()}
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        raise HTTPException(503, "Log source bindings unavailable.") from None


def authorize_source(db, user, project_id, source):
    # Shared process logs have no trustworthy tenant attribution. Source ownership
    # alone is insufficient; only platform admins may inspect file-mode logs.
    if user.role != UserRole.ADMIN:
        raise HTTPException(403, "Shared application logs require administrator access.")
    resource_id = source_bindings(get_settings()).get(source)
    resource = db.scalar(select(InfrastructureResource).join(Project).where(
        InfrastructureResource.id == resource_id, Project.id == project_id, Project.owner_id == user.id,
    )) if resource_id else None
    if resource is None:
        raise HTTPException(404, "Log source not found.")
    settings = get_settings()
    if settings.log_require_stream_id:
        if source not in settings.log_source_streams or resource.resource_type != "docker_container":
            raise HTTPException(503, "Log source identity is not configured.")
        from app.services.prometheus_service import PrometheusClient, PrometheusError
        client = PrometheusClient(settings.prometheus_url, timeout_seconds=5)
        try:
            current = next((r for r in client.query_container_metrics() if r["service"] == source), None)
            if not current or resource.resource_name != source + ":" + current["container_id"]:
                raise HTTPException(409, "Log resource runtime changed; operator rebinding required.")
        except PrometheusError:
            raise HTTPException(503, "Current log source identity unavailable.") from None
        finally:
            client.close()
    return resource


def validate_window(start, end):
    now = datetime.now(timezone.utc)
    if (start.tzinfo is None or end.tzinfo is None or start >= end or
            (end - start).total_seconds() > 3600 or end > now or
            (now - start).total_seconds() > 86400):
        raise HTTPException(422, "Use timezone-aware times within the last 24 hours, spanning at most one hour.")


class LogBackendUnavailable(Exception):
    pass


class LokiReader:
    def __init__(self, base_url, transport=None, streams=None):
        self.base_url, self.transport = base_url, transport
        self.streams = streams or {}

    def search(self, source, start, end, level=None, request_id=None, search=None):
        validate_window(start, end)
        if not QUERY_SLOTS.acquire(blocking=False):
            raise LogBackendUnavailable()
        try:
            return self._search(source, start, end, level, request_id, search)
        finally:
            QUERY_SLOTS.release()

    def _search(self, source, start, end, level=None, request_id=None, search=None):
        query = '{source=' + json.dumps(source) + '} | json'
        expected_stream = self.streams.get(source)
        if expected_stream:
            query += ' | stream_id=' + json.dumps(expected_stream)
        if level == "UNKNOWN":
            query += ' | level=~"UNKNOWN|"'
        elif level:
            query += ' | level=' + json.dumps(level)
        if request_id:
            query += ' | request_id=' + json.dumps(request_id)
        if search:
            query += ' | message =~ ' + json.dumps('(?i).*' + re.escape(search) + '.*')
        params = {"query": query, "start": str(int(start.timestamp() * 1_000_000_000)),
                  "end": str(int(end.timestamp() * 1_000_000_000)), "limit": MAX_RESULTS + 1,
                  "direction": "backward"}
        try:
            deadline = monotonic() + 5
            with httpx.Client(base_url=self.base_url, transport=self.transport, timeout=5,
                              trust_env=False, follow_redirects=False,
                              headers={"Accept-Encoding": "identity"}) as client:
                with client.stream("GET", "/loki/api/v1/query_range", params=params) as response:
                    response.raise_for_status()
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ValueError("Compressed response rejected")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if monotonic() > deadline or len(body) + len(chunk) > MAX_BODY:
                            raise ValueError("Response too large")
                        body.extend(chunk)
            if monotonic() > deadline:
                raise ValueError("Response deadline exceeded")
            payload = json.loads(body)
            if payload["status"] != "success" or payload["data"]["resultType"] != "streams":
                raise ValueError("Invalid response")
            events, seen, count, invalid = [], set(), 0, 0
            for stream in payload["data"]["result"]:
                if stream["stream"].get("source") != source:
                    raise ValueError("Source mismatch")
                for stamp, line in stream["values"]:
                    count += 1
                    if count > MAX_RESULTS + 1:
                        raise ValueError("Result bound exceeded")
                    try:
                        entry = LogEvent.model_validate_json(line).model_dump(exclude_none=True)
                        if expected_stream and entry.get("stream_id") != expected_stream:
                            raise ValueError("Stream identity mismatch")
                        timestamp = datetime.fromtimestamp(int(stamp) / 1e9, timezone.utc)
                        if not start <= timestamp <= end or entry.get("service") != source:
                            raise ValueError("Invalid entry identity/time")
                        if entry.get("level") not in LEVELS and entry.get("level") not in (None, "UNKNOWN"):
                            raise ValueError("Invalid severity")
                        if not re.fullmatch(r"[a-f0-9]{32}", entry.get("event_id", "")):
                            raise ValueError("Invalid event")
                        # Defense in depth: never return arbitrary nested logger payloads.
                        clean = {key: redact(value) for key, value in entry.items() if key in FIELDS}
                        clean.update(timestamp=timestamp.isoformat(), service=source,
                                     level=entry.get("level") or "UNKNOWN",
                                     message=redact(entry.get("message", "")))
                        if level and clean["level"] != level:
                            continue
                        if request_id and clean.get("request_id") != request_id:
                            continue
                        if search and search.lower() not in clean["message"].lower():
                            continue
                        identity = clean["event_id"]
                        if identity not in seen:
                            seen.add(identity)
                            events.append(clean)
                    except (ValueError, TypeError, AttributeError, OverflowError):
                        invalid += 1
            events.sort(key=lambda row: (row["timestamp"], row["event_id"]), reverse=True)
            return {"events": events[:MAX_RESULTS], "truncated": count > MAX_RESULTS,
                    "invalid_entries": invalid}
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            raise LogBackendUnavailable() from None


FILE_PATHS = {"backend": Path("/var/log/aiops/backend/events.jsonl"),
              "minishop": Path("/var/log/aiops/minishop/events.jsonl")}
FILE_SCAN_BYTES = 512 * 1024
FILE_LINE_BYTES = 16 * 1024


class FileLogReader:
    """Read only fixed regular files and two RotatingFileHandler backups.

    A bounded tail is a snapshot, not a complete historical search. No file
    offsets or caller-controlled paths survive between requests.
    """

    def __init__(self, streams=None):
        self.streams = streams or {}

    def search(self, source, start, end, level=None, request_id=None, search=None):
        validate_window(start, end)
        if source not in FILE_PATHS or not QUERY_SLOTS.acquire(blocking=False):
            raise LogBackendUnavailable()
        try:
            return self._search(source, start, end, level, request_id, search)
        except (OSError, ValueError, TypeError, OverflowError):
            raise LogBackendUnavailable() from None
        finally:
            QUERY_SLOTS.release()

    def _search(self, source, start, end, level, request_id, search):
        remaining, invalid, truncated, found = FILE_SCAN_BYTES, 0, False, False
        events, seen = [], set()
        base = FILE_PATHS[source]
        for suffix in ("", ".1", ".2"):
            path = Path(str(base) + suffix)
            try:
                metadata = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(metadata.st_mode):
                raise LogBackendUnavailable()
            found = True
            if remaining == 0:
                truncated |= metadata.st_size > 0
                continue
            # O_NOFOLLOW rejects symlink swaps on Linux; nonblocking avoids FIFO
            # races. Verify the opened inode before any read.
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                         getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
            with os.fdopen(fd, "rb", buffering=0) as handle:
                opened = os.fstat(handle.fileno())
                if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino):
                    raise LogBackendUnavailable()
                size = opened.st_size
                offset = max(0, size - remaining)
                handle.seek(offset)
                tail = handle.read(min(size, remaining))
                remaining -= len(tail)
                truncated |= offset > 0
            if offset:
                # The first fragment may start mid-record; discard conservatively.
                boundary = tail.find(b"\n")
                tail = tail[boundary + 1:] if boundary >= 0 else b""
            position = 0
            while position < len(tail):
                boundary = tail.find(b"\n", position)
                if boundary < 0:
                    invalid += 1  # In-flight final write, not a complete record.
                    break
                length = boundary - position
                if length > FILE_LINE_BYTES:
                    invalid += 1
                    position = boundary + 1
                    continue
                line = tail[position:boundary]
                position = boundary + 1
                try:
                    raw = json.loads(line)
                    entry = LogEvent.model_validate(raw).model_dump(exclude_none=True)
                    expected_stream = self.streams.get(source)
                    if expected_stream and entry.get("stream_id") != expected_stream:
                        raise ValueError("Stream identity mismatch")
                    stamp = datetime.fromisoformat(raw["timestamp"])
                    if stamp.tzinfo is None or entry["service"] != source:
                        raise ValueError("Invalid source/time")
                    if not start <= stamp <= end:
                        continue
                    clean = {key: redact(value) for key, value in entry.items() if key in FIELDS}
                    clean.update(timestamp=stamp.astimezone(timezone.utc).isoformat(),
                                 service=source, level=entry.get("level", "UNKNOWN"),
                                 message=redact(entry["message"]))
                    if level and clean["level"] != level:
                        continue
                    if request_id and clean.get("request_id") != request_id:
                        continue
                    if search and search.lower() not in clean["message"].lower():
                        continue
                    if clean["event_id"] in seen:
                        continue
                    seen.add(clean["event_id"])
                    events.append(clean)
                    events.sort(key=lambda row: (row["timestamp"], row["event_id"]), reverse=True)
                    if len(events) > 100:
                        truncated = True
                        events.pop()
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
                    invalid += 1
        if not found:
            raise LogBackendUnavailable()
        return {"events": events, "truncated": truncated, "invalid_entries": invalid}


def get_log_reader():
    settings = get_settings()
    if not settings.log_search_enabled:
        raise HTTPException(503, "Log search is disabled.")
    if settings.log_require_stream_id and not settings.log_source_streams:
        raise HTTPException(503, "Log stream bindings missing.")
    if settings.log_reader_mode == "file":
        return FileLogReader(streams=settings.log_source_streams)
    return LokiReader(settings.loki_url, streams=settings.log_source_streams)

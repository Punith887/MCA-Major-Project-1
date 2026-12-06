"""Focused file reader checks; no running services or production records."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.config import Settings, get_settings
from app.models.user import UserRole
from app.services import log_service as logs


@pytest.fixture
def files(tmp_path, monkeypatch):
    paths = {source: tmp_path / f"{source}.jsonl" for source in ("backend", "minishop")}
    monkeypatch.setattr(logs, "FILE_PATHS", paths)
    return paths


def record(**changes):
    return {"timestamp": (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(),
            "event_id": uuid4().hex, "service": "backend", "level": "INFO",
            "message": "HTTP request completed", **changes}


def write(path, rows):
    path.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))


def search(source="backend", **filters):
    end = datetime.now(timezone.utc)
    return logs.FileLogReader().search(source, end - timedelta(minutes=30), end, **filters)


def test_rotation_dedup_order_and_filters(files):
    older = record(timestamp=(datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat())
    newer = record(level="ERROR", request_id="a" * 32, message="checkout failed")
    write(files["backend"], [newer])
    write(files["backend"].with_suffix(".jsonl.1"), [older, newer])
    result = search()
    assert [row["event_id"] for row in result["events"]] == [newer["event_id"], older["event_id"]]
    assert not result["truncated"]
    assert len(search(level="ERROR", request_id="a" * 32, search="CHECKOUT")["events"]) == 1
    assert search(level="WARNING")["events"] == []
    assert search(request_id="b" * 32)["events"] == []


def test_file_reader_enforces_rollout_binding_including_backups(files, monkeypatch):
    current = record(stream_id="a" * 32)
    write(files["backend"], [current, record(stream_id="b" * 32)])
    write(files["backend"].with_suffix(".jsonl.1"), [record()])
    monkeypatch.setattr(logs, "get_settings", lambda: SimpleNamespace(
        log_search_enabled=True, log_reader_mode="file", log_require_stream_id=True,
        log_source_streams={"backend": "a" * 32}))
    end = datetime.now(timezone.utc)
    result = logs.get_log_reader().search("backend", end - timedelta(minutes=30), end)
    assert [row["event_id"] for row in result["events"]] == [current["event_id"]]
    assert result["invalid_entries"] == 2


def test_file_reader_required_binding_missing_fails_closed(monkeypatch):
    monkeypatch.setattr(logs, "get_settings", lambda: SimpleNamespace(
        log_search_enabled=True, log_reader_mode="file", log_require_stream_id=True,
        log_source_streams={}))
    with pytest.raises(HTTPException) as error:
        logs.get_log_reader()
    assert error.value.status_code == 503


def test_caps_and_partial_lines(files):
    write(files["backend"], [record() for _ in range(101)])
    assert len(search()["events"]) == 100
    assert search()["truncated"]
    valid = record()
    files["backend"].write_bytes(b"x" * (logs.FILE_SCAN_BYTES + 10) + b"\n" +
                                json.dumps(valid).encode() + b"\n{partial")
    result = search()
    assert result["truncated"] and result["invalid_entries"] == 1
    assert result["events"][0]["event_id"] == valid["event_id"]


def test_malformed_identity_time_severity_and_redaction(files):
    write(files["backend"], [record(service="minishop"), record(level="INVALID"),
          record(timestamp="2026-01-01T00:00:00"), record(event_id="bad"),
          record(message="password=hidden user@example.com Bearer private", token="secret"),
          record(level=None)])
    result = search()
    assert result["invalid_entries"] == 4
    assert len(result["events"]) == 2
    assert "UNKNOWN" in {row["level"] for row in result["events"]}
    assert [row["level"] for row in search(level="UNKNOWN")["events"]] == ["UNKNOWN"]
    for secret in ("hidden", "user@example.com", "private", "secret"):
        assert secret not in json.dumps(result)
    write(files["minishop"], [record(service="minishop")])
    assert all(row["service"] == "minishop" for row in search("minishop")["events"])


def test_missing_permissions_source_and_slots(files, monkeypatch):
    for source in ("backend", "../backend"):
        with pytest.raises(logs.LogBackendUnavailable):
            search(source)
    write(files["backend"], [record()])
    def denied(*args, **kwargs):
        raise PermissionError("private path")
    monkeypatch.setattr(logs.os, "open", denied)
    with pytest.raises(logs.LogBackendUnavailable) as error:
        search()
    assert "private" not in str(error.value)
    logs.QUERY_SLOTS.acquire()
    logs.QUERY_SLOTS.acquire()
    try:
        with pytest.raises(logs.LogBackendUnavailable):
            search()
    finally:
        logs.QUERY_SLOTS.release()
        logs.QUERY_SLOTS.release()


@pytest.mark.parametrize("role", [UserRole.VIEWER, UserRole.DEVOPS_ENGINEER])
def test_shared_files_require_admin_before_database_access(role, monkeypatch):
    monkeypatch.setattr(get_settings(), "log_reader_mode", "file")
    with pytest.raises(HTTPException) as error:
        logs.authorize_source(None, SimpleNamespace(role=role), uuid4(), "backend")
    assert error.value.status_code == 403


def test_admin_still_requires_ownership(monkeypatch):
    monkeypatch.setattr(get_settings(), "log_reader_mode", "file")
    monkeypatch.setattr(get_settings(), "log_source_resources", {"backend": uuid4()})
    db = SimpleNamespace(scalar=lambda statement: None)
    with pytest.raises(HTTPException) as error:
        logs.authorize_source(db, SimpleNamespace(role=UserRole.ADMIN, id=uuid4()), uuid4(), "backend")
    assert error.value.status_code == 404


def test_mode_and_security_gate(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "log_search_enabled", False)
    monkeypatch.setattr(settings, "log_reader_mode", "file")
    with pytest.raises(HTTPException):
        logs.get_log_reader()
    monkeypatch.setattr(settings, "log_search_enabled", True)
    assert isinstance(logs.get_log_reader(), logs.FileLogReader)
    monkeypatch.setattr(settings, "log_reader_mode", "loki")
    assert isinstance(logs.get_log_reader(), logs.LokiReader)
    with pytest.raises(ValueError):
        Settings(environment="test", log_reader_mode="arbitrary", _env_file=None)

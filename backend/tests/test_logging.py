import io
import json
import logging
from datetime import datetime, timezone, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, func, event

from minishop.structured_logging import JsonFormatter, RequestLoggingMiddleware, redact, request_id_context
from app.core.config import get_settings
from app.models import User, Project, InfrastructureResource, Incident, AuditLog
from app.models.user import UserRole
from app.models.incident import IncidentSeverity, IncidentStatus
from app.services.log_service import LokiReader, LogBackendUnavailable
from app.services.log_analysis import analyze_logs
from conftest import TestingSessionLocal
from test_api import register, login


def entry(stamp, **extra):
    return {"event_id": uuid4().hex, "timestamp": stamp.isoformat(), "service": "minishop",
            "level": "ERROR", "message": "HTTP request completed", "status_code": 500,
            "request_id": uuid4().hex, **extra}


def test_redaction_nested_and_bounds():
    value = redact({"password": "secret", "items": [{"authorization": "Bearer abc", "message":
        "token=abc Bearer xyz user@example.com postgresql://user:pass@host/db"}], "many": list(range(50))})
    rendered = json.dumps(value)
    for forbidden in ("secret", "Bearer abc", "Bearer xyz", "user@example.com", "user:pass", "token=abc"):
        assert forbidden not in rendered
    assert len(value["many"]) == 32
    assert redact(float("nan")) is None
    assert "long private value" not in redact('{"password": "long private value"}')


def test_source_binding_file_reloads_and_never_falls_back(tmp_path):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.services.log_service import source_bindings
    path = tmp_path / "bindings"
    config = SimpleNamespace(log_source_resources_file=str(path), log_source_resources={"backend": uuid4()})
    first, second = uuid4(), uuid4()
    path.write_text(json.dumps({"backend": str(first)}))
    assert source_bindings(config) == {"backend": first}
    path.write_text(json.dumps({"backend": str(second)}))
    assert source_bindings(config) == {"backend": second}
    for invalid in ('{partial', '{"backend":"invalid"}', 'x' * 4097):
        path.write_text(invalid)
        with pytest.raises(HTTPException) as error:
            source_bindings(config)
        assert error.value.status_code == 503


def test_redaction_api_keys_multiline_and_truncated_quoted_values():
    assert redact({"api_key": "opaque-value", "apiKey": "another-value"}) == {
        "api_key": "[REDACTED]", "apiKey": "[REDACTED]"}
    for value in ('password="first private\nsecond private"',
                  'token="first private ' + 'second private ' * 500):
        assert "private" not in redact(value)


def test_structured_requests_exceptions_and_context():
    stream = io.StringIO()
    logger = logging.Logger("test.events")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter("backend", "test"))
    logger.addHandler(handler)
    application = FastAPI()
    application.add_middleware(RequestLoggingMiddleware, service="backend", logger=logger)

    @application.get("/items/{item}")
    def normal(item: str):
        return {"ok": True}

    @application.get("/fail")
    def fail():
        raise TimeoutError("password=do-not-log")

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/items/personal-email?token=hidden", headers={"X-Request-ID": "secret", "Authorization": "Bearer hidden"})
        assert len(response.headers["x-request-id"]) == 32
        assert client.get("/fail").status_code == 500
        assert client.get("/unknown-personal-path").status_code == 404
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert lines[0]["path"] == "/items/{item}"
    assert lines[0]["request_id"] == response.headers["x-request-id"]
    assert lines[1]["error_category"] == "timeout"
    assert lines[1]["level"] == "ERROR"
    assert lines[2]["path"] == "[unmatched]"
    assert lines[0]["timestamp"].endswith("+00:00")
    assert request_id_context.get() is None
    for secret in ("personal-email", "hidden", "do-not-log", "unknown-personal-path"):
        assert secret not in stream.getvalue()


def test_formatter_omits_exception_text_and_uvicorn_urls():
    record = logging.LogRecord("uvicorn.error", logging.ERROR, "", 1, "GET /secret?password=abc", (),
                               (ValueError, ValueError("private"), None))
    result = JsonFormatter("backend", "test").format(record)
    assert "private" not in result and "password" not in result and "/secret" not in result
    assert json.loads(result)["exception_type"] == "ValueError"


@pytest.fixture
def log_setup(client, monkeypatch):
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    now = datetime.now(timezone.utc) - timedelta(seconds=2)
    with TestingSessionLocal() as db:
        user = db.scalar(select(User))
        user.role = UserRole.ADMIN
        project = Project(owner_id=user.id, name="Logs")
        db.add(project)
        db.flush()
        resource = InfrastructureResource(project_id=project.id, resource_name="minishop:trusted", resource_type="docker_container")
        db.add(resource)
        db.flush()
        incident = Incident(project_id=project.id, resource_id=resource.id, title="Existing", severity=IncidentSeverity.LOW, detected_at=now)
        db.add(incident)
        db.commit()
        ids = project.id, resource.id, incident.id
    monkeypatch.setattr(get_settings(), "log_source_resources", {"minishop": ids[1]})
    rows = [entry(now - timedelta(seconds=n)) for n in range(12)]

    class Reader:
        def search(self, *args):
            return {"events": rows, "truncated": False, "invalid_entries": 0}

    monkeypatch.setattr("app.api.routes.logs.get_log_reader", lambda: Reader())
    query = {"project_id": str(ids[0]), "source": "minishop", "start": (now - timedelta(minutes=30)).isoformat(), "end": now.isoformat()}
    return headers, query, ids, rows


def test_search_owner_scope_and_pagination(client, log_setup):
    headers, query, ids, rows = log_setup
    assert client.get("/api/logs", params=query).status_code == 401
    first = client.get("/api/logs", params={**query, "page_size": 5}, headers=headers).json()
    second = client.get("/api/logs", params={**query, "page_size": 5, "page": 2}, headers=headers).json()
    assert len(first["events"]) == 5 and first["has_more"]
    assert {r["event_id"] for r in first["events"]}.isdisjoint(r["event_id"] for r in second["events"])
    assert client.get("/api/logs", params={**query, "source": "backend"}, headers=headers).status_code == 404
    register(client, email="other@example.com")
    with TestingSessionLocal() as db:
        other_user = db.scalar(select(User).where(User.email == "other@example.com"))
        other_user.role = UserRole.ADMIN
        db.commit()
    other = {"Authorization": "Bearer " + login(client, email="other@example.com").json()["access_token"]}
    assert client.get("/api/logs", params=query, headers=other).status_code == 404
    assert client.get(f"/api/incidents/{ids[2]}/log-evidence", headers=other).status_code == 404


@pytest.mark.parametrize("role", [UserRole.VIEWER, UserRole.DEVOPS_ENGINEER])
def test_evidence_requires_admin_for_both_methods(client, log_setup, role):
    headers, query, ids, _ = log_setup
    with TestingSessionLocal() as db:
        user = db.scalar(select(User))
        user.role = role
        db.commit()
    url = f"/api/incidents/{ids[2]}/log-evidence"
    assert client.get(url, headers=headers).status_code == 403
    assert client.post(url, json=query, headers=headers).status_code == 403
    assert client.get(url).status_code == 401


def test_evidence_admin_cannot_access_foreign_incident(client, log_setup):
    headers, query, _, _ = log_setup
    url = f"/api/incidents/{uuid4()}/log-evidence"
    assert client.get(url, headers=headers).status_code == 404
    assert client.post(url, json=query, headers=headers).status_code == 404


def test_unknown_query_and_evidence_wording():
    from app.api.routes.logs import LogQuery, normalize_event
    now = datetime.now(timezone.utc)
    query = LogQuery(project_id=uuid4(), source="backend", start=now-timedelta(minutes=5), end=now, level="UNKNOWN")
    assert query.level == "UNKNOWN"
    message = normalize_event({"action": "incident_log_evidence"})["message"]
    assert "does not establish causation" in message


@pytest.mark.parametrize("change", [{"page": 0}, {"page": 11}, {"page_size": 101}, {"request_id": "bad"},
                                   {"start": "2026-01-01T00:00:00"}, {"end": "2099-01-01T00:00:00Z"},
                                   {"search": "a" * 101}, {"level": "nonsense"}])
def test_search_validation(client, log_setup, change):
    headers, query, _, _ = log_setup
    assert client.get("/api/logs", params={**query, **change}, headers=headers).status_code == 422


def test_anomaly_api_unfiltered_and_storage_failure(client, log_setup, monkeypatch):
    headers, query, _, _ = log_setup
    result = client.get("/api/logs/anomalies", params=query, headers=headers).json()
    assert result["status"] == "collecting_baseline"
    assert {f["category"] for f in result["findings"]} == {"error_burst", "repeated_http_failure"}
    assert client.get("/api/logs/anomalies", params={**query, "level": "ERROR"}, headers=headers).status_code == 422
    class Broken:
        def search(self, *args):
            raise LogBackendUnavailable()
    monkeypatch.setattr("app.api.routes.logs.get_log_reader", lambda: Broken())
    assert client.get("/api/logs", params=query, headers=headers).status_code == 503


def test_log_evidence_idempotent_preserves_lifecycle(client, log_setup):
    headers, query, ids, rows = log_setup
    url = f"/api/incidents/{ids[2]}/log-evidence"
    first = client.post(url, json=query, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["created"] is True
    rows.reverse()
    assert client.post(url, json=query, headers=headers).json()["created"] is False
    assert len(client.get(url, headers=headers).json()) == 1
    with TestingSessionLocal() as db:
        incident = db.get(Incident, ids[2])
        assert incident.status == IncidentStatus.OPEN and incident.severity == IncidentSeverity.LOW
        assert db.scalar(select(func.count()).select_from(Incident)) == 1
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "incident_log_evidence")) == 1


def test_evidence_rollback_and_viewer_denied(client, log_setup):
    headers, query, ids, _ = log_setup
    from conftest import test_engine
    def reject(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO audit_logs"):
            from sqlalchemy.exc import OperationalError
            raise OperationalError(statement, parameters, Exception("private"))
    event.listen(test_engine, "before_cursor_execute", reject)
    try:
        assert client.post(f"/api/incidents/{ids[2]}/log-evidence", json=query, headers=headers).status_code == 503
    finally:
        event.remove(test_engine, "before_cursor_execute", reject)
    with TestingSessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "incident_log_evidence")) == 0
        user = db.scalar(select(User))
        user.role = UserRole.VIEWER
        db.commit()
    assert client.post(f"/api/incidents/{ids[2]}/log-evidence", json=query, headers=headers).status_code == 403


def test_loki_filters_dedup_redaction_and_escaping():
    end = datetime.now(timezone.utc)
    row = entry(end, message="password=hidden", token="do-not-return")
    def respond(request):
        q = request.url.params["query"]
        assert '{source="minishop"}' in q and request.url.params["limit"] == "1001"
        payload = {"status": "success", "data": {"resultType": "streams", "result": [
            {"stream": {"source": "minishop"}, "values": [[str(int(end.timestamp()*1e9)), json.dumps(row)]] * 2}]}}
        return httpx.Response(200, json=payload)
    reader = LokiReader("http://test", httpx.MockTransport(respond))
    result = reader.search("minishop", end - timedelta(minutes=1), end)
    assert len(result["events"]) == 1
    assert "hidden" not in json.dumps(result) and "do-not-return" not in json.dumps(result)
    assert reader.search("minishop", end - timedelta(minutes=1), end, level="INFO")["events"] == []
    assert reader.search("minishop", end - timedelta(minutes=1), end, search='" } |= "escape')["events"] == []


@pytest.mark.parametrize("payload", [{}, {"status": "error"}, {"status": "success", "data": {"resultType": "streams", "result": [
    {"stream": {"source": "backend"}, "values": []}]}}])
def test_loki_malformed_or_foreign_source_rejected(payload):
    reader = LokiReader("http://test", httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    now = datetime.now(timezone.utc)
    with pytest.raises(LogBackendUnavailable):
        reader.search("minishop", now - timedelta(minutes=1), now)


def test_sparse_normal_incomplete_and_new_patterns():
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=30)
    assert analyze_logs([], start, end)["findings"] == []
    normal = [entry(end - timedelta(minutes=i), level="INFO", status_code=200) for i in range(6, 25)]
    assert analyze_logs(normal, start, end)["findings"] == []
    burst = [entry(end - timedelta(seconds=i), exception_type="TimeoutError", error_category="timeout") for i in range(50)]
    result = analyze_logs(normal + burst, start, end)
    assert result["status"] == "ready"
    assert {"new_exception_pattern", "timeout", "volume_increase"}.issubset(f["category"] for f in result["findings"])
    assert analyze_logs(burst, start, end, truncated=True)["findings"] == []
    assert analyze_logs(burst, start, end, invalid_entries=1)["status"] == "incomplete_data"


def test_rotation_and_failed_sink_do_not_break_logging(tmp_path):
    from minishop.structured_logging import QuietRotatingHandler
    destination = tmp_path / "events.jsonl"
    handler = QuietRotatingHandler(destination, maxBytes=256, backupCount=2)
    logger = logging.Logger("isolated")
    logger.addHandler(handler)
    for _ in range(100):
        logger.warning("x" * 80)
    handler.close()
    assert len(list(tmp_path.glob("events.jsonl*"))) == 3
    assert sum(f.stat().st_size for f in tmp_path.iterdir()) <= 3 * 256
    # Simulate an unavailable file at emit time, without touching real directories.
    handler = QuietRotatingHandler(tmp_path / "missing" / "log", delay=True)
    logger.handlers = [handler]
    logger.warning("password=must-not-be-printed")
    handler.close()


@pytest.mark.parametrize("change", [{"status_code": True}, {"request_id": {"token": "secret"}},
                                   {"exception_type": "bad class"}, {"level": "INVALID"}])
def test_loki_bad_events_mark_incomplete(change):
    end = datetime.now(timezone.utc)
    row = entry(end, **change)
    payload = {"status": "success", "data": {"resultType": "streams", "result": [{
        "stream": {"source": "minishop"}, "values": [[str(int(end.timestamp()*1e9)), json.dumps(row)]]}]}}
    reader = LokiReader("http://test", httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    result = reader.search("minishop", end - timedelta(minutes=1), end)
    assert result["events"] == [] and result["invalid_entries"] == 1


def test_loki_timeout_oversize_and_concurrency_bound():
    from app.services.log_service import QUERY_SLOTS, MAX_BODY
    now = datetime.now(timezone.utc)
    def timeout(request):
        raise httpx.ReadTimeout("private connection details")
    for transport in (httpx.MockTransport(timeout), httpx.MockTransport(lambda req: httpx.Response(200, content=b"x" * (MAX_BODY + 1)))):
        with pytest.raises(LogBackendUnavailable):
            LokiReader("http://test", transport).search("minishop", now - timedelta(minutes=1), now)
    QUERY_SLOTS.acquire()
    QUERY_SLOTS.acquire()
    try:
        with pytest.raises(LogBackendUnavailable):
            LokiReader("http://test").search("minishop", now - timedelta(minutes=1), now)
    finally:
        QUERY_SLOTS.release()
        QUERY_SLOTS.release()


def test_loki_rejects_compression_and_slow_drip(monkeypatch):
    from app.services import log_service
    now = datetime.now(timezone.utc)
    class SlowBody(httpx.SyncByteStream):
        def __iter__(self):
            yield b'{'
            yield b'}'
    clock = iter([0, 1, 6])
    monkeypatch.setattr(log_service, "monotonic", lambda: next(clock))
    reader = LokiReader("http://test", httpx.MockTransport(
        lambda req: httpx.Response(200, stream=SlowBody())))
    with pytest.raises(LogBackendUnavailable):
        reader.search("minishop", now - timedelta(minutes=1), now)
    monkeypatch.setattr(log_service, "monotonic", lambda: 0)
    def compressed(request):
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(200, headers={"content-encoding": "gzip"}, stream=SlowBody())
    with pytest.raises(LogBackendUnavailable):
        LokiReader("http://test", httpx.MockTransport(compressed)).search(
            "minishop", now - timedelta(minutes=1), now)


def test_log_writer_rejects_symlinks_and_hardlinks(tmp_path):
    import os
    from minishop.structured_logging import QuietRotatingHandler
    if not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("Linux deployment filesystem protection")
    target = tmp_path / "target"
    target.write_text("unchanged")
    link = tmp_path / "events.jsonl"
    link.symlink_to(target)
    with pytest.raises(OSError):
        QuietRotatingHandler(link)
    link.unlink()
    os.link(target, link)
    with pytest.raises(OSError):
        QuietRotatingHandler(link)
    assert target.read_text() == "unchanged"


def test_disabled_search_and_incident_time_scope(client, log_setup, monkeypatch):
    headers, query, ids, _ = log_setup
    assert client.get("/api/logs", params={**query, "incident_id": str(uuid4())}, headers=headers).status_code == 404
    from app.services.log_service import get_log_reader
    monkeypatch.setattr("app.api.routes.logs.get_log_reader", get_log_reader)
    monkeypatch.setattr(get_settings(), "log_search_enabled", False)
    assert client.get("/api/logs", params=query, headers=headers).status_code == 503


def test_evidence_rejects_foreign_resource_and_incomplete_data(client, log_setup, monkeypatch):
    headers, query, ids, rows = log_setup
    with TestingSessionLocal() as db:
        other = InfrastructureResource(project_id=ids[0], resource_name="other", resource_type="docker_container")
        db.add(other)
        db.flush()
        incident = Incident(project_id=ids[0], resource_id=other.id, title="Other", severity=IncidentSeverity.LOW)
        db.add(incident)
        db.commit()
        other_id = incident.id
    assert client.post(f"/api/incidents/{other_id}/log-evidence", json=query, headers=headers).status_code == 404
    class Incomplete:
        def search(self, *args):
            return {"events": rows, "truncated": True, "invalid_entries": 0}
    monkeypatch.setattr("app.api.routes.logs.get_log_reader", lambda: Incomplete())
    assert client.post(f"/api/incidents/{ids[2]}/log-evidence", json=query, headers=headers).status_code == 422


def test_loki_json_stream_filter_rejects_old_and_missing_rollout_ids():
    end = datetime.now(timezone.utc)
    expected = "a" * 32
    rows = [entry(end, stream_id=expected), entry(end, stream_id="b" * 32), entry(end)]
    def respond(request):
        assert request.url.params["query"] == '{source="minishop"} | json | stream_id="' + expected + '"'
        return httpx.Response(200, json={"status": "success", "data": {
            "resultType": "streams", "result": [{"stream": {"source": "minishop"},
            "values": [[str(int(end.timestamp() * 1e9)), json.dumps(row)] for row in rows]}]}})
    result = LokiReader("http://test", httpx.MockTransport(respond),
                        streams={"minishop": expected}).search("minishop", end - timedelta(minutes=1), end)
    assert [row["event_id"] for row in result["events"]] == [rows[0]["event_id"]]
    assert result["invalid_entries"] == 2


@pytest.mark.parametrize("role", [UserRole.VIEWER, UserRole.DEVOPS_ENGINEER])
def test_log_search_denies_non_admin_before_reader(client, log_setup, monkeypatch, role):
    headers, query, _, _ = log_setup
    with TestingSessionLocal() as db:
        db.scalar(select(User)).role = role
        db.commit()
    monkeypatch.setattr("app.api.routes.logs.get_log_reader",
                        lambda: pytest.fail("Unauthorized request reached reader"))
    assert client.get("/api/logs", params=query, headers=headers).status_code == 403


@pytest.mark.parametrize("runtime,expected_status", [("a" * 64, 200), ("b" * 64, 409)])
def test_gcp_log_binding_matches_current_runtime(client, log_setup, monkeypatch, runtime, expected_status):
    headers, query, ids, _ = log_setup
    with TestingSessionLocal() as db:
        db.get(InfrastructureResource, ids[1]).resource_name = "minishop:" + "a" * 64
        db.commit()
    monkeypatch.setattr(get_settings(), "log_require_stream_id", True)
    monkeypatch.setattr(get_settings(), "log_source_streams", {"minishop": "a" * 32})
    class Metrics:
        def __init__(self, *args, **kwargs): pass
        def query_container_metrics(self):
            return [{"service": "minishop", "container_id": runtime}]
        def close(self): pass
    monkeypatch.setattr("app.services.prometheus_service.PrometheusClient", Metrics)
    assert client.get("/api/logs", params=query, headers=headers).status_code == expected_status


def test_formatter_stream_identity_is_operator_controlled(monkeypatch):
    monkeypatch.setenv("LOG_STREAM_ID", "a" * 32)
    record = logging.LogRecord("test", logging.INFO, "", 1, "Safe event", (), None)
    record.event_fields = {"stream_id": "b" * 32}
    formatter = JsonFormatter("backend", "test")
    assert json.loads(formatter.format(record))["stream_id"] == "a" * 32
    monkeypatch.setenv("LOG_STREAM_ID", "invalid")
    assert "stream_id" not in json.loads(formatter.format(record))


def test_gcp_log_binding_missing_stream_fails_closed(client, log_setup, monkeypatch):
    headers, query, _, _ = log_setup
    monkeypatch.setattr(get_settings(), "log_require_stream_id", True)
    monkeypatch.setattr(get_settings(), "log_source_streams", {})
    monkeypatch.setattr("app.api.routes.logs.get_log_reader",
                        lambda: pytest.fail("Unbound request reached reader"))
    assert client.get("/api/logs", params=query, headers=headers).status_code == 503


def test_log_rotation_preserves_json_and_bounds_backups(tmp_path):
    from minishop.structured_logging import QuietRotatingHandler
    path = tmp_path / "events.jsonl"
    handler = QuietRotatingHandler(path, maxBytes=512, backupCount=2, encoding="utf-8")
    handler.setFormatter(JsonFormatter("backend", "test"))
    logger = logging.Logger("rotation-test")
    logger.addHandler(handler)
    try:
        for _ in range(20):
            logger.info("HTTP request completed")
    finally:
        handler.close()
    assert path.exists()
    assert (tmp_path / "events.jsonl.1").exists()
    assert (tmp_path / "events.jsonl.2").exists()
    assert not (tmp_path / "events.jsonl.3").exists()
    for file in tmp_path.iterdir():
        for line in file.read_text(encoding="utf-8").splitlines():
            assert json.loads(line)["service"] == "backend"

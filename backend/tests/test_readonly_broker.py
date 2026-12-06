"""Read-only broker security and contract tests; no real Docker or deployment."""
import asyncio
import http.client
import importlib.util
import io
import json
from pathlib import Path
import socket
import threading
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.services.remediation_executor import BrokerExecutor, ExecutorFailure
from app.services import remediation_service
from test_remediation import setup, proposal, execute, records

TOKEN = "t" * 43
RUNTIME = "a" * 64


@pytest.fixture
def modules(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "monitoring/docker-stats"))
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, root / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return (load("readonly_test_broker", "monitoring/remediation-broker/broker.py"),
            load("stats_test_broker", "monitoring/docker-stats/broker.py"))


@pytest.fixture
def binding():
    return {"resource_id": str(uuid4()), "project_id": str(uuid4()), "runtime_id": RUNTIME,
            "compose_project": "mca-major-project-1", "service": "minishop"}


def docker_record(runtime=RUNTIME, **labels):
    return {"Id": runtime, "State": "running", "Status": "Up (healthy)",
            "Labels": {"com.docker.compose.project": "mca-major-project-1",
                       "com.docker.compose.service": "minishop",
                       "com.docker.compose.oneoff": "false", **labels},
            "Mounts": ["private"], "Names": ["private"]}


def reduced(binding):
    return {"id": binding["runtime_id"], "project": binding["compose_project"],
            "service": "minishop", "state": "running", "health": "healthy"}


def path(binding, endpoint="health"):
    return (f"/v1/minishop/{endpoint}?resource_id={binding['resource_id']}"
            f"&runtime_id={binding['runtime_id']}")


@pytest.mark.parametrize("auth", [None, "", "Bearer wrong", "Basic " + TOKEN])
def test_authentication_precedes_any_inventory_access(modules, binding, auth):
    broker, _ = modules
    def forbidden(*args):
        pytest.fail("Unauthenticated inventory access")
    policy = broker.Policy(TOKEN, binding, forbidden)
    assert policy.handle("GET", path(binding), auth)[0] == 401


@pytest.mark.parametrize("method", ["POST", "DELETE", "PUT", "PATCH", "CONNECT", "HEAD", "OPTIONS", "TRACE"])
def test_mutation_methods_never_contact_stats(modules, binding, method):
    broker, _ = modules
    policy = broker.Policy(TOKEN, binding, lambda *args: pytest.fail("Mutation reached upstream"))
    assert policy.handle(method, path(binding), "Bearer " + TOKEN)[0] == 405


@pytest.mark.parametrize("suffix", ["restart", "../health", "%68ealth", "health/"])
def test_endpoint_allowlist(modules, binding, suffix):
    broker, _ = modules
    policy = broker.Policy(TOKEN, binding, lambda *args: pytest.fail("Arbitrary path forwarded"))
    assert policy.handle("GET", path(binding, suffix), "Bearer " + TOKEN)[0] == 404


def test_binding_and_duplicate_parameters_fail_before_upstream(modules, binding):
    broker, _ = modules
    policy = broker.Policy(TOKEN, binding, lambda *args: pytest.fail("Unbound request forwarded"))
    foreign = {**binding, "resource_id": str(uuid4())}
    assert policy.handle("GET", path(foreign), "Bearer " + TOKEN)[0] == 409
    assert policy.handle("GET", path(binding) + "&runtime_id=" + RUNTIME, "Bearer " + TOKEN)[0] == 400


def test_fresh_identity_endpoint_ignores_cache_and_denies_duplicates(modules):
    _, stats = modules
    rows = [docker_record()]
    policy = stats.Policy("mca-major-project-1", lambda _: rows)
    assert policy.handle("GET", "/minishop/identity")[1]["id"] == RUNTIME
    rows[:] = [docker_record("b" * 64)]
    assert policy.handle("GET", "/minishop/identity")[1]["id"] == "b" * 64
    rows.append(docker_record())
    assert policy.handle("GET", "/minishop/identity")[0] == 409


@pytest.mark.parametrize("label,value", [
    ("com.docker.compose.project", "foreign"),
    ("com.docker.compose.service", "postgres"),
    ("com.docker.compose.oneoff", "true"),
])
def test_stats_identity_rechecks_compose_scope(modules, label, value):
    _, stats = modules
    policy = stats.Policy("mca-major-project-1", lambda _: [docker_record(**{label: value})])
    assert policy.handle("GET", "/minishop/identity")[0] == 409


def test_runtime_replacement_during_diagnostics_is_rejected(modules, binding):
    broker, _ = modules
    identities = iter([reduced(binding), {**reduced(binding), "id": "b" * 64}])
    def upstream(endpoint, deadline):
        return next(identities) if endpoint == "/minishop/identity" else {"memory_usage_bytes": 42}
    policy = broker.Policy(TOKEN, binding, upstream)
    assert policy.handle("GET", path(binding, "diagnostics"), "Bearer " + TOKEN) == (503, {"error": "snapshot_unavailable"})


@pytest.mark.parametrize("state,health,healthy,running", [
    ("running", "healthy", True, True), ("running", "none", False, True),
    ("running", "starting", False, True), ("running", "unhealthy", False, True),
    ("exited", "healthy", False, False),
])
def test_health_never_inferred_from_running_alone(modules, binding, state, health, healthy, running):
    broker, _ = modules
    row = {**reduced(binding), "state": state, "health": health}
    policy = broker.Policy(TOKEN, binding, lambda *args: row)
    code, body = policy.handle("GET", path(binding), "Bearer " + TOKEN)
    assert code == 200
    assert body["healthy"] is healthy and body["running"] is running
    assert body["cpu_percent"] is None


def test_deadline_and_bounded_header_reader(modules, binding):
    broker, _ = modules
    now = [0.]
    def slow(*args):
        now[0] += 2
        return reduced(binding)
    policy = broker.Policy(TOKEN, binding, slow, clock=lambda: now[0])
    assert policy.handle("GET", path(binding), "Bearer " + TOKEN)[0] == 503
    reader = broker.BoundedReader(io.BytesIO(b"x" * (broker.MAX_BODY + 1)))
    with pytest.raises(ValueError):
        reader.readline()


@pytest.mark.parametrize("raw", [b"", b"x" * 42, b"x" * 131, b"x y" * 20, b"\xff" * 43])
def test_secret_files_fail_closed_without_inline_fallback(modules, tmp_path, raw):
    broker, _ = modules
    secret = tmp_path / "token"
    secret.write_bytes(raw)
    with pytest.raises(ValueError):
        broker.read_token(secret)
    settings = Settings(_env_file=None, environment="test",
                        remediation_broker_token="inline-ignored",
                        remediation_broker_token_file=str(secret))
    assert settings.remediation_broker_token.get_secret_value() == ""
    assert "inline-ignored" not in settings.model_dump_json()


def test_valid_and_missing_secret_files(modules, tmp_path):
    broker, _ = modules
    secret = tmp_path / "token"
    secret.write_text(TOKEN + "\n")
    assert broker.read_token(secret) == TOKEN
    settings = Settings(_env_file=None, environment="test", remediation_broker_token_file=str(secret))
    assert settings.remediation_broker_token.get_secret_value() == TOKEN
    assert TOKEN not in settings.model_dump_json()
    missing = Settings(_env_file=None, environment="test", remediation_broker_token_file=str(tmp_path / "missing"))
    assert missing.remediation_broker_token.get_secret_value() == ""


def test_binding_file_rejects_unknown_fields_and_arbitrary_service(modules, binding, tmp_path):
    broker, _ = modules
    for changed in ({**binding, "command": "restart"}, {**binding, "service": "postgres"},
                    {**binding, "runtime_id": RUNTIME[:12]}, {**binding, "project_id": "invalid"}):
        with pytest.raises(ValueError):
            broker.validate_binding(changed)
    file = tmp_path / "binding"
    file.write_text(json.dumps(binding))
    assert broker.read_binding(file) == binding
    file.write_bytes(b"x" * 4097)
    with pytest.raises(ValueError):
        broker.read_binding(file)


def test_http_framing_and_sanitized_errors(modules, binding):
    broker, _ = modules
    server = broker.Server(("127.0.0.1", 0), broker.Handler)
    server.policy = broker.Policy(TOKEN, binding, lambda *args: reduced(binding))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        connection.request("GET", path(binding), headers={"Authorization": "Bearer " + TOKEN})
        response = connection.getresponse()
        assert response.status == 200 and len(response.read()) <= broker.MAX_BODY
        connection.close()
        for headers in ["Authorization: Bearer " + TOKEN + "\r\nAuthorization: Bearer " + TOKEN,
                        "Transfer-Encoding: chunked", "Content-Length: 1", "Upgrade: websocket"]:
            with socket.create_connection(server.server_address, timeout=2) as sock:
                sock.sendall((f"GET {path(binding)} HTTP/1.1\r\nHost: localhost\r\n{headers}\r\n\r\n").encode())
                reply = sock.recv(8192)
                assert b"400" in reply.split(b"\r\n", 1)[0]
                assert TOKEN.encode() not in reply
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_executor_to_real_policies_preserves_approval_cooldown_and_audits(client, setup, modules, monkeypatch):
    broker, stats = modules
    config = setup[2]
    config.remediation_readonly_enabled = True
    config.remediation_broker_token = SecretStr(TOKEN)
    binding = {"resource_id": str(config.remediation_resource_id), "project_id": setup[1]["project_id"],
               "runtime_id": RUNTIME, "compose_project": "mca-major-project-1", "service": "minishop"}
    docker_calls = []
    def docker(endpoint):
        docker_calls.append(endpoint)
        if "/containers/json?" in endpoint:
            return [docker_record()]
        assert endpoint == f"/v1.47/containers/{RUNTIME}/stats?stream=false&one-shot=true"
        return {"cpu_stats": {"cpu_usage": {"total_usage": 1}, "system_cpu_usage": 10, "online_cpus": 1},
                "memory_stats": {"usage": 123, "limit": 1024}, "secret": "must-not-escape"}
    stats_policy = stats.Policy("mca-major-project-1", docker)
    def upstream(endpoint, deadline):
        code, body = stats_policy.handle("GET", endpoint)
        if code != 200:
            raise ValueError()
        return body
    policy = broker.Policy(TOKEN, binding, upstream)
    def respond(request):
        code, body = policy.handle(request.method, request.url.raw_path.decode(), request.headers.get("authorization"))
        return httpx.Response(code, json=body)
    monkeypatch.setattr(remediation_service, "BrokerExecutor",
                        lambda settings: BrokerExecutor(settings, transport=httpx.MockTransport(respond)))
    pending = proposal(client, setup, approve=False, action="resource_diagnostics")
    assert execute(client, setup, pending, dry_run=False).status_code == 409
    assert docker_calls == []
    approved = client.post(f"/api/remediation/proposals/{pending['id']}/decision", headers=setup[0],
                           json={"decision": "approve", "expected_version": 1, "reason": "Reviewed"}).json()
    response = execute(client, setup, approved, dry_run=False)
    assert response.status_code == 200
    result = response.json()
    assert result["state"] == "SUCCEEDED"
    assert result["result"]["infrastructure_changed"] is False
    assert result["health"]["before"]["memory_bytes"] == 123
    assert "must-not-escape" not in response.text and TOKEN not in response.text
    from sqlalchemy import select
    from app.models import AuditLog
    from conftest import TestingSessionLocal
    with TestingSessionLocal() as db:
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.resource_id == pending["id"])))
        assert {"remediation_proposed", "remediation_approve", "remediation_started", "remediation_finished"} <= set(actions)
    calls = len(docker_calls)
    assert execute(client, setup, approved, dry_run=False).json()["id"] == result["id"]
    assert len(docker_calls) == calls
    other = proposal(client, setup, request_key="cooldown-broker-test")
    assert execute(client, setup, other, dry_run=False).status_code == 409
    config.remediation_emergency_disabled = True
    with pytest.raises(ExecutorFailure, match="emergency_disabled"):
        asyncio.run(BrokerExecutor(config).inspect(config.remediation_resource_id, RUNTIME))
    with pytest.raises(ExecutorFailure, match="actual_restart_disabled"):
        asyncio.run(BrokerExecutor(config).restart(config.remediation_resource_id, RUNTIME, uuid4()))
    assert len(docker_calls) == calls


@pytest.mark.parametrize("kind", ["oversized", "compressed"])
def test_executor_rejects_unbounded_or_encoded_response(modules, binding, kind):
    config = Settings(_env_file=None, environment="test", remediation_readonly_enabled=True,
                      remediation_broker_token=TOKEN, remediation_resource_id=binding["resource_id"],
                      remediation_runtime_id=RUNTIME)
    def respond(request):
        return (httpx.Response(200, content=b"x" * 8193) if kind == "oversized"
                else httpx.Response(200, headers={"Content-Encoding": "gzip"}, content=b""))
    with pytest.raises(ExecutorFailure, match="invalid_broker_response"):
        asyncio.run(BrokerExecutor(config, transport=httpx.MockTransport(respond)).inspect(
            config.remediation_resource_id, RUNTIME))


@pytest.mark.parametrize("mode", ["oversized", "compressed", "error"])
def test_stats_transport_bounds_and_closes_connection(modules, monkeypatch, mode):
    from unittest.mock import MagicMock
    broker, _ = modules
    connection = MagicMock()
    response = connection.getresponse.return_value
    response.status = 503 if mode == "error" else 200
    response.getheader.return_value = "gzip" if mode == "compressed" else "identity"
    response.read.return_value = b"x" * (broker.MAX_UPSTREAM + 1)
    monkeypatch.setattr(broker, "UnixConnection", lambda *args, **kwargs: connection)
    monkeypatch.setattr(broker.threading, "Timer", MagicMock())
    with pytest.raises(ValueError):
        broker.stats_request("/minishop/identity", broker.time.monotonic() + 1)
    connection.close.assert_called_once()
    if mode == "oversized":
        response.read.assert_called_once_with(broker.MAX_UPSTREAM + 1)


def test_expired_stats_deadline_never_opens_socket(modules, monkeypatch):
    broker, _ = modules
    monkeypatch.setattr(broker, "UnixConnection", lambda *args, **kwargs: pytest.fail("Expired request opened socket"))
    with pytest.raises(TimeoutError):
        broker.stats_request("/minishop/identity", broker.time.monotonic() - 1)

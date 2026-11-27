from contextlib import contextmanager
from threading import Lock, Event
from unittest.mock import patch, MagicMock
from uuid import UUID
import pytest

from sqlalchemy import select, func

from app.models.audit_log import AuditLog
from app.models.incident import Incident
from app.models.infrastructure_resource import InfrastructureResource
from app.services.automatic_detection import AutomaticDetector, SUCCESS, FAILURE, monitor_status, postgres_lease
from app.services.prometheus_service import PrometheusError
from conftest import TestingSessionLocal, test_engine
from test_http_detection import setup as http_setup, Source
from app.models.user import User, UserRole
from test_api import register, login


@pytest.fixture
def setup(http_setup):
    with TestingSessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == 'student@example.com'))
        owner.role = UserRole.DEVOPS_ENGINEER
        db.commit()
    return http_setup


@contextmanager
def granted():
    yield True


def worker(source, now, lease=granted):
    source.close = lambda: None
    return AutomaticDetector(test_engine, TestingSessionLocal, lambda: source, lease=lease, clock=lambda: now[0])


def count(model):
    with TestingSessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_default_off_owner_controls_and_validation(client, setup):
    source, headers, resource, _ = setup
    path = f'/api/monitoring/resources/{resource["id"]}/automatic-detection'
    assert client.get(path).status_code == 401
    assert client.post(path, json={'enabled': True}, headers=headers).status_code == 200
    assert client.get(path, headers=headers).json()['state'] == 'unavailable'
    assert client.post(path, json={'enabled': False}, headers=headers).json()['state'] == 'paused'
    before = count(AuditLog)
    client.post(path, json={'enabled': False}, headers=headers)
    assert count(AuditLog) == before
    for value in [0, 14, 301, 15.5, True]:
        assert client.post(path, json={'enabled': True, 'interval_seconds': value}, headers=headers).status_code == 422
    register(client, email='other@example.com')
    other = {'Authorization':'Bearer '+login(client, email='other@example.com').json()['access_token']}
    assert client.get(path, headers=other).status_code == 404
    assert client.post(path, json={'enabled': True}, headers=other).status_code == 403
    with TestingSessionLocal() as db:
        non_owner = db.scalar(select(User).where(User.email == 'other@example.com'))
        non_owner.role = UserRole.DEVOPS_ENGINEER
        db.commit()
    assert client.post(path, json={'enabled': True}, headers=other).status_code == 404


def test_scheduler_baseline_new_error_restart_no_browser_and_pause(client, setup):
    source, headers, resource, manual = setup
    path = f'/api/monitoring/resources/{resource["id"]}/automatic-detection'
    now = [1000.]
    first = worker(source, now)
    first.tick()
    assert count(Incident) == 0
    client.post(path, json={'enabled': True}, headers=headers)
    first.tick()  # Browser makes no detection call; worker establishes baseline.
    before = count(AuditLog)
    first.tick()
    assert count(AuditLog) == before  # Persisted interval prevents duplicate work.
    now[0] = 1015.
    source.sample.update(counter=2, sample_time=1015.)
    second = worker(source, now)
    second.tick()  # New instance reuses DB checkpoint and configuration.
    assert count(Incident) == 1
    assert client.post(manual, headers=headers).json()['state'] == 'unchanged'
    now[0] = 1030.
    second.tick()
    assert count(Incident) == 1
    client.post(path, json={'enabled': False}, headers=headers)
    now[0] = 1045.
    source.sample.update(counter=3, sample_time=1045.)
    second.tick()
    assert count(Incident) == 1


def test_failure_isolated_recovery_reset_and_honest_status(client, setup):
    source, headers, resource, _ = setup
    path = f'/api/monitoring/resources/{resource["id"]}/automatic-detection'
    client.post(path, json={'enabled': True}, headers=headers)
    now = [1000.]
    detector = worker(source, now)
    detector.tick()
    now[0] = 1015.
    with patch.object(source, 'query_minishop_http', side_effect=PrometheusError('secret must not appear')):
        detector.tick()
    with TestingSessionLocal() as db:
        row = db.scalar(select(AuditLog).where(AuditLog.action == FAILURE))
        assert row.details['error'] == 'telemetry_unavailable'
        assert 'secret' not in str(row.details)
    now[0] = 1030.
    source.sample.update(counter=0, process_start=1020., sample_time=1030.)
    detector.tick()
    assert count(Incident) == 0
    with TestingSessionLocal() as db:
        r = db.get(InfrastructureResource, UUID(resource['id']))
        with patch.object(test_engine.dialect, 'name', 'postgresql'):
            status = monitor_status(db, r, True, now=1030.)
            assert status['state'] == 'active' and status['last_success_time'] == 1030.
            assert monitor_status(db, r, True, now=1200.)['state'] == 'unavailable'
            assert monitor_status(db, r, False, now=1030.)['state'] == 'unavailable'


def test_multiple_instances_exclusion_and_nonoverlap(client, setup):
    source, headers, resource, _ = setup
    client.post(f'/api/monitoring/resources/{resource["id"]}/automatic-detection', json={'enabled':True}, headers=headers)
    shared = Lock()
    @contextmanager
    def lease():
        acquired = shared.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired: shared.release()
    now = [1000.]
    first, second = worker(source, now, lease), worker(source, now, lease)
    original = source.query_minishop_http
    def nested():
        second.tick()  # Simulates a second process while first owns DB lease.
        first.tick()  # Same process cannot overlap itself either.
        return original()
    with patch.object(source, 'query_minishop_http', side_effect=nested):
        first.tick()
    now[0] = 1015.
    source.sample.update(counter=2, sample_time=1015.)
    first.tick()
    second.tick()
    assert count(Incident) == 1
    with TestingSessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action==SUCCESS)) == 2


def test_postgres_lease_uses_transaction_and_fail_closed_for_sqlite():
    with postgres_lease(test_engine) as ok:
        assert ok is False
    engine = MagicMock()
    engine.dialect.name = 'postgresql'
    connection = engine.begin.return_value.__enter__.return_value
    connection.scalar.return_value = False
    with postgres_lease(engine) as ok:
        assert ok is False
    assert 'pg_try_advisory_xact_lock' in str(connection.scalar.call_args.args[0])
    engine.begin.return_value.__exit__.assert_called_once()


def test_background_thread_detects_without_browser_poll(client, setup):
    source, headers, resource, manual = setup
    client.post(manual, headers=headers)  # Existing persisted baseline.
    client.post(f'/api/monitoring/resources/{resource["id"]}/automatic-detection',
                json={'enabled': True}, headers=headers)
    source.sample.update(counter=2, sample_time=1015.)
    called = Event()
    original = source.query_minishop_http
    def observed():
        called.set()
        return original()
    detector = worker(source, [1015.])
    with patch.object(source, 'query_minishop_http', side_effect=observed):
        detector.start()
        try:
            assert called.wait(5)
        finally:
            detector.stop()
    assert not detector.thread.is_alive()
    assert count(Incident) == 1

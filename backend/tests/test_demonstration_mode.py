"""D1 isolation: SQLite fixtures and mocked telemetry/lease, no service access."""
from unittest.mock import MagicMock, patch
from uuid import UUID

import pytest
from sqlalchemy import event, select

from app.models import AuditLog, InfrastructureResource, User
from app.models.user import UserRole
from app.services.automatic_detection import CONFIG, preferences
from app.services.demonstration_mode import MODE, change_mode, mode_status, pause_verified
from conftest import TestingSessionLocal
from test_api import login, register
from test_http_detection import setup


def role(value, email="student@example.com"):
    with TestingSessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        user.role = value
        db.commit()


def endpoints(resource):
    base = f'/api/monitoring/resources/{resource["id"]}'
    return base + '/demonstration-mode', base + '/automatic-detection'


def audits():
    with TestingSessionLocal() as db:
        return [(a.id, a.action, a.resource_id, a.details) for a in db.scalars(select(AuditLog).order_by(AuditLog.id))]


def test_mode_status_preserves_runtime_mismatch():
    with patch("app.services.demonstration_mode.latest", return_value=None), patch(
        "app.services.demonstration_mode.monitor_status",
        return_value={"enabled": True, "state": "runtime_mismatch"},
    ):
        assert mode_status(MagicMock(), MagicMock(), True)["effective_state"] == "runtime_mismatch"


@pytest.mark.parametrize("actor_role", [UserRole.ADMIN, UserRole.DEVOPS_ENGINEER])
def test_modes_snapshot_interval_restore_idempotency_and_history(client, setup, actor_role):
    source, headers, resource, manual = setup
    role(actor_role)
    path, legacy = endpoints(resource)
    client.post(manual, headers=headers)
    source.sample.update(counter=2, sample_time=1015.)
    client.post(manual, headers=headers)
    incidents = client.get('/api/incidents', headers=headers).json()
    client.post(legacy, headers=headers, json={'enabled': True, 'interval_seconds': 73})
    history = audits()
    initial = client.get(path, headers=headers).json()
    assert initial['requested_mode'] is None and initial['revision'] == 0
    assert audits() == history  # GET never persists preferences or snapshots.
    payload = {'mode': 'manual', 'expected_revision': 0}
    result = client.post(path, headers=headers, json=payload)
    assert result.status_code == 200
    state = result.json()
    assert state['requested_mode'] == 'manual'
    assert state['effective_state'] == 'pause_unverified'  # SQLite cannot certify a PG lease.
    assert state['monitor']['enabled'] is False
    assert state['monitor']['interval_seconds'] == 73
    assert state['original_configuration'] == {'enabled': True, 'interval_seconds': 73}
    saved = audits()
    assert client.post(path, headers=headers, json=payload).status_code == 200
    assert audits() == saved
    state = client.post(path, headers=headers, json={'mode': 'aiops', 'expected_revision': state['revision']}).json()
    assert state['monitor']['enabled'] is True and state['effective_state'] == 'unavailable'
    assert state['original_configuration'] == {'enabled': True, 'interval_seconds': 73}
    restore = {'mode': 'restore', 'expected_revision': state['revision']}
    state = client.post(path, headers=headers, json=restore).json()
    assert state['restored'] and not state['restore_available']
    assert state['requested_mode'] is None and state['monitor']['interval_seconds'] == 73
    saved = audits()
    assert client.post(path, headers=headers, json=restore).status_code == 200
    assert audits() == saved
    assert audits()[:len(history)] == history
    assert client.get('/api/incidents', headers=headers).json() == incidents


def test_auth_roles_ownership_and_no_viewer_legacy_bypass(client, setup):
    _, headers, resource, _ = setup
    path, legacy = endpoints(resource)
    payload = {'mode': 'manual', 'expected_revision': 0}
    before = audits()
    assert client.get(path).status_code == 401
    assert client.post(path, json=payload).status_code == 401
    assert client.get(path, headers=headers).status_code == 200
    assert client.post(path, headers=headers, json=payload).status_code == 403
    assert client.post(legacy, headers=headers, json={'enabled': False}).status_code == 403
    register(client, email='other@example.com')
    role(UserRole.ADMIN, 'other@example.com')
    other = {'Authorization': 'Bearer ' + login(client, email='other@example.com').json()['access_token']}
    assert client.get(path, headers=other).status_code == 404
    assert client.post(path, headers=other, json=payload).status_code == 404
    assert client.post(legacy, headers=other, json={'enabled': False}).status_code == 404
    assert audits()[:len(before)] == before
    assert not any(row[1] in (MODE, CONFIG) for row in audits())


def test_external_config_conflict_even_when_values_changed_back(client, setup):
    _, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, legacy = endpoints(resource)
    state = client.post(path, headers=headers, json={'mode': 'manual', 'expected_revision': 0}).json()
    for enabled in (True, False):
        assert client.post(legacy, headers=headers, json={'enabled': enabled, 'interval_seconds': 15}).status_code == 200
    before = audits()
    state = client.get(path, headers=headers).json()
    assert state['configuration_conflict'] and not state['restore_available']
    for mode in ('restore', 'aiops'):
        assert client.post(path, headers=headers, json={'mode': mode, 'expected_revision': state['revision']}).status_code == 409
    assert audits() == before
    result = client.post(path, headers=headers, json={'mode': 'manual', 'expected_revision': state['revision']})
    assert result.status_code == 200
    assert result.json()['monitor']['enabled'] is False
    assert result.json()['configuration_conflict'] is False
    assert audits()[:len(before)] == before


def test_stale_revision_invalid_requests_and_resource_isolation(client, setup):
    _, headers, resource, _ = setup
    role(UserRole.DEVOPS_ENGINEER)
    path, _ = endpoints(resource)
    with TestingSessionLocal() as db:
        unrelated = InfrastructureResource(project_id=UUID(resource['project_id']), resource_name='minishop:' + 'b'*64,
                                           resource_type='docker_container')
        db.add(unrelated)
        db.commit()
        other_id = unrelated.id
    assert client.post(path, headers=headers, json={'mode': 'restore', 'expected_revision': 0}).status_code == 409
    state = client.post(path, headers=headers, json={'mode': 'aiops', 'expected_revision': 0}).json()
    before = audits()
    assert client.post(path, headers=headers, json={'mode': 'manual', 'expected_revision': 0}).status_code == 409
    for payload in ({'mode': 'invalid', 'expected_revision': 0}, {'mode': 'manual'},
                    {'mode': 'manual', 'expected_revision': True},
                    {'mode': 'manual', 'expected_revision': state['revision'], 'interval_seconds': 20}):
        assert client.post(path, headers=headers, json=payload).status_code == 422
    with TestingSessionLocal() as db:
        assert preferences(db, other_id) == {'enabled': False, 'interval_seconds': 15}
    assert audits() == before


@pytest.mark.parametrize('barrier, expected', [(False, 'pausing'), (True, 'paused'), (None, 'pause_unverified')])
def test_effective_pause_requires_exclusion_evidence(client, setup, barrier, expected):
    _, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, _ = endpoints(resource)
    with patch('app.services.demonstration_mode.pause_verified', return_value=barrier):
        state = client.post(path, headers=headers, json={'mode': 'manual', 'expected_revision': 0}).json()
    assert state['requested_mode'] == 'manual' and state['effective_state'] == expected
    assert state['recovery_available'] is False


def test_pause_barrier_uses_existing_nonblocking_worker_lock():
    db = MagicMock()
    db.get_bind.return_value.dialect.name = 'postgresql'
    db.scalar.return_value = False
    assert pause_verified(db) is False
    assert 'pg_try_advisory_xact_lock' in str(db.scalar.call_args.args[0])
    assert db.scalar.call_args.args[1] == {'key': 78123002}
    with TestingSessionLocal() as isolated:
        assert pause_verified(isolated) is None


@pytest.mark.parametrize('started, expected', [(0, 'awaiting_cycle'), (9999999999, 'active')])
def test_old_cycle_cannot_verify_new_enable(client, setup, started, expected):
    _, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, _ = endpoints(resource)
    client.post(path, headers=headers, json={'mode': 'aiops', 'expected_revision': 0})
    with TestingSessionLocal() as db:
        r = db.get(InfrastructureResource, UUID(resource['id']))
        with patch('app.services.demonstration_mode.monitor_status', return_value={
            'enabled': True, 'state': 'active', 'last_attempt': {'started_at': started},
        }):
            assert mode_status(db, r, True)['effective_state'] == expected


def test_mode_and_config_rollback_together(client, setup):
    _, _, resource, _ = setup
    before = audits()
    with TestingSessionLocal() as db:
        r = db.get(InfrastructureResource, UUID(resource['id']))
        user = db.scalar(select(User))
        def fail(_):
            raise RuntimeError('isolated failure')
        event.listen(db, 'before_commit', fail)
        with pytest.raises(RuntimeError):
            change_mode(db, r, user, 'aiops', 0, validate_enable=lambda resource: None)
        db.rollback()
    assert audits() == before


def test_restore_original_disabled_configuration(client, setup):
    _, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, _ = endpoints(resource)
    state = client.post(path, headers=headers, json={'mode': 'aiops', 'expected_revision': 0}).json()
    restored = client.post(path, headers=headers, json={'mode': 'restore', 'expected_revision': state['revision']}).json()
    assert restored['monitor']['enabled'] is False
    assert restored['monitor']['interval_seconds'] == 15
    # A subsequent session captures a fresh original configuration.
    next_state = client.post(path, headers=headers, json={'mode': 'manual', 'expected_revision': restored['revision']}).json()
    assert next_state['original_configuration'] == {'enabled': False, 'interval_seconds': 15}


@pytest.fixture(autouse=True)
def enable_worker_config_for_controls(client, monkeypatch):
    # The client lifespan is already running, so no background worker is started.
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "auto_detector_enabled", True)


def test_manual_disables_retired_preference_without_global_worker(client, setup, monkeypatch):
    from app.core.config import get_settings
    source, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, legacy = endpoints(resource)
    assert client.post(legacy, headers=headers, json={"enabled": True}).status_code == 200
    monkeypatch.setattr(get_settings(), "auto_detector_enabled", False)
    with patch.object(source, "query_container_metrics", side_effect=AssertionError("Disable queried telemetry")):
        result = client.post(path, headers=headers, json={"mode": "manual", "expected_revision": 0})
    assert result.status_code == 200
    assert result.json()["monitor"]["enabled"] is False
    assert result.json()["effective_state"] == "pause_unverified"


def test_restore_enabled_snapshot_revalidates_runtime(client, setup):
    source, headers, resource, _ = setup
    role(UserRole.ADMIN)
    path, legacy = endpoints(resource)
    client.post(legacy, headers=headers, json={"enabled": True})
    state = client.post(path, headers=headers, json={"mode": "manual", "expected_revision": 0}).json()
    before = audits()
    with patch.object(source, "query_container_metrics", return_value=[{"service": "minishop", "container_id": "b" * 64}]):
        result = client.post(path, headers=headers, json={"mode": "restore", "expected_revision": state["revision"]})
    assert result.status_code == 409
    assert audits() == before

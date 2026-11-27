from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, event

from app.api.dependencies import get_prometheus_client
from app.main import app
from app.models.audit_log import AuditLog
from app.models.incident import Incident, IncidentSeverity
from app.models.user import User
from app.services.prometheus_service import PrometheusClient, PrometheusError
from app.services.http_detection_service import detect_http_failure
from conftest import TestingSessionLocal
from test_api import register, login

IDENTITY = "a" * 64


class Source:
    def __init__(self):
        self.sample = dict(counter=1, process_start=900., sample_time=1000., container_id=IDENTITY)

    def query_container_metrics(self):
        return [{"service": "minishop", "container_id": IDENTITY}]

    def query_minishop_http(self):
        return self.sample.copy()


@pytest.fixture
def setup(client):
    source = Source()
    app.dependency_overrides[get_prometheus_client] = lambda: source
    register(client)
    headers = {"Authorization": "Bearer " + login(client).json()["access_token"]}
    project = client.post('/api/projects', json={"name": "HTTP test"}, headers=headers).json()
    resource = client.post('/api/monitoring/container-resources', json={
        "project_id": project['id'], "service": "minishop"}, headers=headers).json()
    return source, headers, resource, f'/api/monitoring/resources/{resource["id"]}/http-detect'


def test_baseline_new_failure_durable_dedup_and_history(client, setup):
    source, headers, resource, path = setup
    with TestingSessionLocal() as db:
        historical = Incident(project_id=UUID(resource['project_id']), resource_id=UUID(resource['id']),
                              title='Historical', severity=IncidentSeverity.LOW)
        db.add(historical)
        db.commit()
        old_id = str(historical.id)
    assert client.post(path, headers=headers).json()['state'] == 'baseline'
    assert len(client.get('/api/incidents', headers=headers).json()) == 1
    source.sample.update(counter=2, sample_time=1015.)
    first = client.post(path, headers=headers).json()
    assert first['state'] == 'detected' and first['errors_detected'] == 1
    # Fresh client/source instance represents backend memory loss; cursor is in DB.
    restarted = Source()
    restarted.sample = source.sample.copy()
    app.dependency_overrides[get_prometheus_client] = lambda: restarted
    for _ in range(3):
        assert client.post(path, headers=headers).json()['incident_id'] is None
    restarted.sample['sample_time'] = 1030.
    assert client.post(path, headers=headers).json()['state'] == 'unchanged'
    with TestingSessionLocal() as db:
        assert len(list(db.scalars(select(AuditLog).where(
            AuditLog.action == 'minishop_http_checkpoint')))) == 2
    incidents = client.get('/api/incidents', headers=headers).json()
    assert len(incidents) == 2
    created = next(row for row in incidents if row['id'] == first['incident_id'])
    assert created['resource_id'] == resource['id'] and created['status'] == 'open'
    assert 'not Isolation Forest' in created['description']
    assert next(row for row in incidents if row['id'] == old_id)['status'] == 'open'


def test_later_error_creates_separate_incident_and_batch_has_evidence(client, setup):
    source, headers, _, path = setup
    client.post(path, headers=headers)
    source.sample.update(counter=2, sample_time=1015.)
    first = client.post(path, headers=headers).json()
    source.sample.update(counter=4, sample_time=1030.)
    second = client.post(path, headers=headers).json()
    assert second['errors_detected'] == 2 and second['incident_id'] != first['incident_id']
    assert len(client.get('/api/incidents', headers=headers).json()) == 2
    assert client.post(path, headers=headers).json()['incident_id'] is None


@pytest.mark.parametrize('restart', [False, True])
def test_counter_reset_or_new_process_rebaseline(client, setup, restart):
    source, headers, _, path = setup
    client.post(path, headers=headers)
    source.sample.update(counter=0 if not restart else 5, sample_time=1020.)
    if restart:
        source.sample['process_start'] = 1010.
    assert client.post(path, headers=headers).json()['state'] == 'reset_baseline'
    assert client.get('/api/incidents', headers=headers).json() == []
    source.sample.update(counter=source.sample['counter'] + 1, sample_time=1035.)
    assert client.post(path, headers=headers).json()['errors_detected'] == 1
    assert client.post(path, headers=headers).json()['state'] == 'unchanged'


def test_auth_ownership_runtime_and_missing_do_not_advance(client, setup):
    source, headers, _, path = setup
    assert client.post(path).status_code == 401
    register(client, email='other@example.com')
    other = {'Authorization': 'Bearer ' + login(client, email='other@example.com').json()['access_token']}
    assert client.post(path, headers=other).status_code == 404
    client.post(path, headers=headers)
    with patch.object(source, 'query_minishop_http', side_effect=PrometheusError('missing')):
        assert client.post(path, headers=headers).status_code == 503
    source.sample.update(counter=2, sample_time=1015., container_id='b'*64)
    assert client.post(path, headers=headers).status_code == 409
    source.sample['container_id'] = IDENTITY
    assert client.post(path, headers=headers).json()['errors_detected'] == 1
    source.sample.update(counter=1, sample_time=1000.)
    assert client.post(path, headers=headers).json()['state'] == 'unchanged'


def test_failed_commit_rolls_back_incident_and_cursor(client, setup):
    source, headers, resource, path = setup
    client.post(path, headers=headers)
    source.sample.update(counter=2, sample_time=1015.)
    with TestingSessionLocal() as db:
        user = db.scalar(select(User).where(User.email == 'student@example.com'))
        def fail(session):
            raise RuntimeError('injected test commit failure')
        event.listen(db, 'before_commit', fail)
        with pytest.raises(RuntimeError):
            detect_http_failure(db, user, UUID(resource['id']), source)
        event.remove(db, 'before_commit', fail)
    assert client.get('/api/incidents', headers=headers).json() == []
    assert client.post(path, headers=headers).json()['errors_detected'] == 1


@pytest.mark.parametrize('mode', ['valid', 'missing', 'stale', 'down', 'nan', 'duplicate', 'skew', 'fraction'])
def test_http_scrape_validation(mode):
    def handler(request):
        query = request.url.params['query']
        value = 1 if query.startswith('up') else 900 if query.startswith('minishop_process') else 2
        stamp = 990
        if mode == 'stale': stamp = 940
        if mode == 'skew' and query.startswith('up'): stamp = 989
        if mode == 'down' and query.startswith('up'): value = 0
        if mode == 'nan': value = 'NaN'
        if mode == 'fraction' and query.startswith('minishop_http'): value = 1.5
        row = {'metric': {}, 'values': [[stamp, str(value)]]}
        return httpx.Response(200, json={'status': 'success', 'data': {'resultType': 'matrix',
            'result': [] if mode == 'missing' else [row, row] if mode == 'duplicate' else [row]}})
    source = PrometheusClient('http://test', transport=httpx.MockTransport(handler))
    try:
        with patch('app.services.prometheus_service.time.time', return_value=1000), patch.object(
            source, 'query_container_metrics', return_value=[{'service': 'minishop', 'container_id': IDENTITY}]):
            if mode == 'valid':
                assert source.query_minishop_http()['counter'] == 2
            else:
                with pytest.raises(PrometheusError): source.query_minishop_http()
    finally:
        source.close()

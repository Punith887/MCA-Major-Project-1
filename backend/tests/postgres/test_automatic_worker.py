"""Opt-in disposable PostgreSQL verification; never uses the application DB."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from sqlalchemy import select, func

from test_incident_concurrency import sessions
from app.models import User, Project, InfrastructureResource, AuditLog, Incident
from app.services.automatic_detection import AutomaticDetector, CONFIG, SUCCESS, monitor_status


def test_real_postgres_worker_exclusion_and_restart(sessions):
    identity = 'a' * 64
    with sessions() as db:
        owner = User(full_name='Test owner', email=f'{uuid4()}@example.test', hashed_password='test-only')
        project = Project(name='Worker isolation test', owner=owner)
        resource = InfrastructureResource(project=project, resource_name='minishop:'+identity, resource_type='docker_container')
        db.add(resource)
        db.flush()
        rid = resource.id
        db.add_all([
            AuditLog(user_id=owner.id, action=CONFIG, resource_type='infrastructure_resource', resource_id=str(rid),
                     details={'enabled':True, 'interval_seconds':15}),
            AuditLog(user_id=owner.id, action='minishop_http_checkpoint', resource_type='infrastructure_resource', resource_id=str(rid),
                     details={'counter':2,'process_start':900.,'sample_time':1000.,'container_id':identity}),
        ])
        db.commit()
    entered, release = Event(), Event()
    calls = []
    class Source:
        def query_container_metrics(self):
            return [{"service": "minishop", "container_id": identity}]
        def query_minishop_http(self):
            calls.append(1)
            entered.set()
            assert release.wait(5)
            return {'counter':3,'process_start':900.,'sample_time':1015.,'container_id':identity}
        def close(self): pass
    engine = sessions.kw['bind']
    first = AutomaticDetector(engine, sessions, Source, clock=lambda:1015.)
    rival = AutomaticDetector(engine, sessions, Source, clock=lambda:1015.)
    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(first.tick)
        try:
            assert entered.wait(5)
            pool.submit(rival.tick).result(timeout=3)
            assert len(calls) == 1  # Real PG lock rejected rival before fetching.
        finally:
            release.set()
        running.result(timeout=5)
    restarted = AutomaticDetector(engine, sessions, Source, clock=lambda:1030.)
    restarted.tick()
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Incident).where(Incident.resource_id==rid)) == 1
        assert db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.resource_id==str(rid), AuditLog.action==SUCCESS)) == 2
        status = monitor_status(db, db.get(InfrastructureResource,rid), True, now=1030.)
        assert status['state']=='active' and status['detected_incidents']==1

"""Dedicated disposable PostgreSQL tests; NEVER point at production.

Synthetic forecasts are imported as fixtures, not replayed into Prometheus.
"""
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, OperationalError
from app.models import User, Project, InfrastructureResource, PredictiveAlert, PredictiveRiskState
from app.models.user import UserRole
from app.services.predictive_persistence import persist_predictive_alerts
from test_persistence import forecast, IDENTITY

URL = os.environ.get('G4_DATABASE_URL')
if not URL:
    raise unittest.SkipTest('Requires the dedicated G4 isolated PostgreSQL runner.')
if '@g4-postgres/' not in URL or not URL.endswith('/g4_tests'):
    raise RuntimeError('Only the isolated g4-postgres/g4_tests database is allowed.')
engine = create_engine(URL)


def seed():
    with Session(engine) as db:
        user=User(full_name='Synthetic PG fixture',email=str(uuid4())+'@example.invalid',hashed_password='fixture',role=UserRole.DEVOPS_ENGINEER)
        db.add(user); db.flush()
        project=Project(name='Synthetic PG fixture',owner_id=user.id)
        db.add(project); db.flush()
        resource=InfrastructureResource(project_id=project.id,resource_name='minishop:'+IDENTITY,resource_type='docker_container',prometheus_job='docker-containers')
        db.add(resource); db.commit()
        return user.id,resource.id


class PostgresTests(unittest.TestCase):
    def setUp(self):
        self.uid,self.rid=seed()
        self.at=datetime.now(timezone.utc)-timedelta(seconds=30)

    def apply(self,peak=85,at=None):
        with Session(engine) as db:
            result=persist_predictive_alerts(db,self.uid,self.rid,forecast(at or self.at,peak))
            db.commit()
            return result

    def snapshot(self):
        with Session(engine) as db:
            state=db.get(PredictiveRiskState,(self.rid,'cpu'))
            rows=list(db.scalars(select(PredictiveAlert).where(PredictiveAlert.resource_id==self.rid)))
            return len(rows),state.active_risk if state else None,state.episode_id if state else None

    def concurrent(self,peak,at):
        barrier=Barrier(2)
        def worker():
            barrier.wait(timeout=10)
            return self.apply(peak,at)['cpu']
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(worker) for _ in range(2)]
            return [f.result(timeout=20) for f in futures]

    def test_concurrent_duplicate(self):
        self.assertCountEqual(self.concurrent(85,self.at),['new_alert','outdated_evaluation'])
        self.assertEqual(self.snapshot()[:2],(1,'high'))

    def test_concurrent_escalation(self):
        self.apply(); episode=self.snapshot()[2]
        self.assertCountEqual(self.concurrent(95,self.at+timedelta(seconds=1)),['risk_escalation','outdated_evaluation'])
        self.assertEqual(self.snapshot(),(2,'critical',episode))

    def test_stale_observation(self):
        self.apply(); before=self.snapshot()
        payload=forecast(self.at+timedelta(seconds=1),40)
        payload['cpu']['latest_sample_at']=(self.at-timedelta(minutes=3)).isoformat()
        with Session(engine) as db:
            self.assertEqual(persist_predictive_alerts(db,self.uid,self.rid,payload)['cpu'],'stale_observation')
            db.commit()
        self.assertEqual(self.snapshot(),before)

    def test_row_lock_and_consistency(self):
        with Session(engine) as first:
            first.execute(select(InfrastructureResource).where(InfrastructureResource.id==self.rid).with_for_update())
            with Session(engine) as second:
                second.execute(text("SET LOCAL lock_timeout = '200ms'"))
                with self.assertRaises(OperationalError) as caught:
                    persist_predictive_alerts(second,self.uid,self.rid,forecast(self.at))
                self.assertEqual(caught.exception.orig.sqlstate,'55P03')
                second.rollback()
            self.assertEqual(self.snapshot(),(0,None,None))
            first.rollback()
        self.apply()
        self.assertEqual(self.snapshot()[:2],(1,'high'))

    def test_atomic_rollback(self):
        self.apply(); before=self.snapshot()
        with Session(engine) as db:
            persist_predictive_alerts(db,self.uid,self.rid,forecast(self.at+timedelta(seconds=1),95))
            # Real database failure after both alert and state flushes.
            with self.assertRaises(IntegrityError):
                db.execute(text('INSERT INTO predictive_risk_states (resource_id, metric) VALUES (:id, :metric)'),{'id':self.rid,'metric':'cpu'})
            db.rollback()
        self.assertEqual(self.snapshot(),before)

    def test_unique_constraint(self):
        self.apply()
        with Session(engine) as db:
            original=db.scalar(select(PredictiveAlert).where(PredictiveAlert.resource_id==self.rid))
            fields={c.name:getattr(original,c.name) for c in PredictiveAlert.__table__.columns if c.name not in ('id','created_at')}
            db.add(PredictiveAlert(**fields))
            with self.assertRaises(IntegrityError) as caught: db.flush()
            self.assertEqual(caught.exception.orig.sqlstate,'23505')
            db.rollback()
        self.assertEqual(self.snapshot()[0],1)

    def test_foreign_key_constraint(self):
        with Session(engine) as db:
            db.add(PredictiveRiskState(resource_id=uuid4(),metric='cpu',active_risk='normal',episode_id=None,last_evaluated_at=self.at,last_observation_at=self.at))
            with self.assertRaises(IntegrityError) as caught: db.flush()
            self.assertEqual(caught.exception.orig.sqlstate,'23503')
            db.rollback()


def restart_phase(phase):
    if phase=='seed-restart':
        uid,rid=seed()
        at=datetime.now(timezone.utc)-timedelta(seconds=20)
        with Session(engine) as db:
            persist_predictive_alerts(db,uid,rid,forecast(at))
            db.execute(text('CREATE TABLE g4_restart_marker (resource_id uuid, owner_id uuid, episode_id uuid, fingerprint text)'))
            state=db.get(PredictiveRiskState,(rid,'cpu'))
            alert=db.scalar(select(PredictiveAlert).where(PredictiveAlert.resource_id==rid))
            db.execute(text('INSERT INTO g4_restart_marker VALUES (:r,:u,:e,:f)'),{'r':rid,'u':uid,'e':state.episode_id,'f':alert.fingerprint})
            db.commit()
        print('Restart marker and alert committed.')
    else:
        with Session(engine) as db:
            rid,uid,episode,fingerprint=db.execute(text('SELECT * FROM g4_restart_marker')).one()
            state=db.get(PredictiveRiskState,(rid,'cpu'))
            assert state.episode_id==episode and state.active_risk=='high'
            result=persist_predictive_alerts(db,uid,rid,forecast(datetime.now(timezone.utc)))
            db.commit()
            rows=list(db.scalars(select(PredictiveAlert).where(PredictiveAlert.resource_id==rid)))
            assert len(rows)==1 and rows[0].fingerprint==fingerprint
            assert result['cpu']=='duplicate_suppressed'
        print('PASS: PostgreSQL restart retained episode/fingerprint; duplicate suppressed.')


if __name__=='__main__':
    restart_phase(sys.argv[1])

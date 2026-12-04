"""Synthetic SQLite fixtures, not production telemetry or PostgreSQL lock proof.

Independent unittest discovery avoids the production/backend conftest entirely.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import Session
from app.database.base import Base
from app.models import User, Project, InfrastructureResource, PredictiveAlert, PredictiveRiskState
from app.models.user import UserRole
from app.services.predictive_persistence import persist_predictive_alerts

IDENTITY='a'*64


def database(path):
    engine=create_engine('sqlite:///'+str(path))
    @event.listens_for(engine,'connect')
    def foreign_keys(connection,_):
        connection.execute('PRAGMA foreign_keys=ON')
    return engine


def seed(engine):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user=User(full_name='Synthetic Owner',email='owner@example.invalid',hashed_password='not-a-login',role=UserRole.DEVOPS_ENGINEER)
        db.add(user); db.flush()
        project=Project(name='Synthetic isolated test',owner_id=user.id)
        db.add(project); db.flush()
        resource=InfrastructureResource(project_id=project.id,resource_name='minishop:'+IDENTITY,resource_type='docker_container',prometheus_job='docker-containers')
        db.add(resource); db.commit()
        return user.id,resource.id


def forecast(at,peak=85):
    def metric(value):
        return {'data_quality':{'status':'valid'},'current_value':50,'latest_sample_at':at.isoformat(),
                'algorithm':'Synthetic fixture','validation':{'mae':0},'warnings':[],
                'predictions':[{'minutes':m,'timestamp':(at+timedelta(minutes=m)).isoformat(),'predicted_value':value} for m in (5,15,30)]}
    return {'source':'minishop','container_id':IDENTITY,'generated_at':at.isoformat(),'cpu':metric(peak),'memory':metric(40)}


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.engine=database(Path(self.directory.name)/'test.sqlite')
        self.addCleanup(self.engine.dispose)
        self.owner,self.resource=seed(self.engine)
        self.at=datetime.now(timezone.utc)-timedelta(seconds=90)

    def apply(self,peak=85,change=None):
        self.at+=timedelta(seconds=1)
        payload=forecast(self.at,peak)
        if change: change(payload)
        with Session(self.engine) as db:
            result=persist_predictive_alerts(db,self.owner,self.resource,payload)
            db.commit()
        return result

    def snapshot(self):
        with Session(self.engine) as db:
            alerts=list(db.scalars(select(PredictiveAlert)))
            state=db.get(PredictiveRiskState,(self.resource,'cpu'))
            return len(alerts),state.active_risk if state else None,state.episode_id if state else None

    def test_initial_high(self):
        self.assertEqual(self.apply()['cpu'],'new_alert')
        self.assertEqual(self.snapshot()[:2],(1,'high'))
        self.assertIsNotNone(self.snapshot()[2])

    def test_repeat_deduplicated(self):
        self.apply(); before=self.snapshot()
        self.assertEqual(self.apply()['cpu'],'duplicate_suppressed')
        self.assertEqual(self.snapshot(),before)

    def test_escalation(self):
        self.apply(); episode=self.snapshot()[2]
        self.assertEqual(self.apply(95)['cpu'],'risk_escalation')
        self.assertEqual(self.snapshot(),(2,'critical',episode))
        with Session(self.engine) as db:
            rows=list(db.scalars(select(PredictiveAlert)))
            self.assertEqual({r.severity for r in rows},{'high','critical'})
            self.assertEqual(len({r.fingerprint for r in rows}),2)

    def test_critical_to_high(self):
        self.apply(95); before=self.snapshot()
        self.assertEqual(self.apply(85)['cpu'],'duplicate_suppressed')
        self.assertEqual(self.snapshot(),before)

    def test_recovery(self):
        self.apply()
        self.assertEqual(self.apply(40)['cpu'],'risk_cleared')
        self.assertEqual(self.snapshot(),(1,'normal',None))

    def test_new_episode(self):
        self.apply(); episode=self.snapshot()[2]
        self.apply(40); self.apply()
        self.assertEqual(self.snapshot()[:2],(2,'high'))
        self.assertNotEqual(self.snapshot()[2],episode)

    def test_stale_observation(self):
        self.apply(); before=self.snapshot()
        result=self.apply(40,lambda f:f['cpu'].update(latest_sample_at=(self.at-timedelta(minutes=3)).isoformat()))
        self.assertEqual(result['cpu'],'stale_observation')
        self.assertEqual(self.snapshot(),before)

    def test_replayed_observation(self):
        self.apply(); before=self.snapshot(); old=self.at.isoformat()
        result=self.apply(40,lambda f:f['cpu'].update(latest_sample_at=old))
        self.assertEqual(result['cpu'],'outdated_observation')
        self.assertEqual(self.snapshot(),before)

    def test_missing_telemetry_does_not_recover(self):
        self.apply(); before=self.snapshot()
        result=self.apply(40,lambda f:f['cpu'].update(data_quality={'status':'insufficient'}))
        self.assertEqual(result['cpu'],'telemetry_unavailable')
        self.assertEqual(self.snapshot(),before)

    def test_viewer_rejected(self):
        with Session(self.engine) as db:
            db.get(User,self.owner).role=UserRole.VIEWER; db.commit()
        with self.assertRaises(PermissionError): self.apply()
        self.assertEqual(self.snapshot(),(0,None,None))

    def test_inactive_rejected(self):
        with Session(self.engine) as db:
            db.get(User,self.owner).is_active=False; db.commit()
        with self.assertRaises(PermissionError): self.apply()
        self.assertEqual(self.snapshot(),(0,None,None))

    def test_foreign_resource_rejected(self):
        with Session(self.engine) as db:
            other=User(full_name='Other fixture',email='other@example.invalid',hashed_password='not-a-login',role=UserRole.DEVOPS_ENGINEER)
            db.add(other); db.commit(); self.owner=other.id
        with self.assertRaises(PermissionError): self.apply()
        self.assertEqual(self.snapshot(),(0,None,None))

    def test_wrong_container_rejected(self):
        with self.assertRaises(ValueError): self.apply(change=lambda f:f.update(container_id='b'*64))
        self.assertEqual(self.snapshot(),(0,None,None))

    def test_stale_forecast_rejected(self):
        with self.assertRaises(ValueError): self.apply(change=lambda f:f.update(generated_at=(self.at-timedelta(minutes=5)).isoformat()))
        self.assertEqual(self.snapshot(),(0,None,None))

    def test_separate_process_restart(self):
        path=str(Path(self.directory.name)/'restart.sqlite')
        def run(phase):
            r=subprocess.run([sys.executable,__file__,phase,path],check=True,capture_output=True,text=True,timeout=30)
            return json.loads(r.stdout)
        first=run('write'); second=run('reopen')
        self.assertNotEqual(first['pid'],second['pid'])
        self.assertEqual(first['alerts'],1)
        self.assertEqual(second['alerts'],1)
        self.assertEqual(first['episode'],second['episode'])
        self.assertEqual(second['result'],'duplicate_suppressed')


def process_phase(phase,path):
    engine=database(path)
    if phase=='write': seed(engine)
    with Session(engine) as db:
        user=db.scalar(select(User)); resource=db.scalar(select(InfrastructureResource))
        at=datetime.now(timezone.utc)-(timedelta(seconds=10) if phase=='write' else timedelta())
        result=persist_predictive_alerts(db,user.id,resource.id,forecast(at))
        db.commit()
        state=db.get(PredictiveRiskState,(resource.id,'cpu'))
        print(json.dumps({'pid':os.getpid(),'alerts':len(list(db.scalars(select(PredictiveAlert)))),'episode':str(state.episode_id),'result':result['cpu']}))
    engine.dispose()


if __name__=='__main__':
    process_phase(*sys.argv[1:])

"""Isolated operator/security tests. All accounts are synthetic."""
import os
os.environ['ENVIRONMENT'] = 'test'
os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['AUTO_DETECTOR_ENABLED'] = 'false'
os.environ['PREDICTIVE_MONITOR_ENABLED'] = 'false'

import unittest
from uuid import uuid4
from sqlalchemy import create_engine, select, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.exc import IntegrityError
from app.database.base import Base
from app.models import User, Project, AuditLog
from app.models.user import UserRole
from app.operator_cli import promote, main


class OperatorTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread':False})
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine)
        with self.sessions.begin() as db:
            user=User(full_name='Fixture',email='fixture@example.invalid',hashed_password='unchanged-fixture',role=UserRole.VIEWER)
            db.add(user); db.flush()
            project=Project(name='Fixture project',owner_id=user.id)
            db.add(project); db.flush()
            self.uid,self.pid=user.id,project.id
        self.kw=dict(user_id=self.uid,project_id=self.pid,expected_role='viewer',reason='Approved isolated test',operator='test-operator')

    def apply(self, **changes):
        return promote(self.sessions,**(self.kw | {'apply':True,'confirm_user':self.uid} | changes))

    def state(self):
        with self.sessions() as db:
            user=db.get(User,self.uid)
            return user.role,user.hashed_password,db.get(Project,self.pid).owner_id,len(list(db.scalars(select(AuditLog))))

    def test_dry_run_no_writes(self):
        statements=[]
        def capture(conn,cursor,statement,parameters,context,executemany): statements.append(statement.upper())
        event.listen(self.engine,'before_cursor_execute',capture)
        before=self.state()
        self.assertEqual(promote(self.sessions,**self.kw)['mode'],'dry-run')
        self.assertEqual(self.state(),before)
        self.assertFalse(any(s.lstrip().startswith(('INSERT','UPDATE','DELETE')) for s in statements))

    def test_success_preserves_identity_and_ownership(self):
        self.apply()
        self.assertEqual(self.state(),(UserRole.DEVOPS_ENGINEER,'unchanged-fixture',self.uid,1))

    def test_audit_metadata(self):
        self.apply()
        with self.sessions() as db:
            row=db.scalar(select(AuditLog))
            self.assertEqual(row.action,'operator_role_promoted')
            self.assertEqual(row.resource_id,str(self.uid))
            self.assertIsNone(row.user_id)  # OS operator, not impersonated target
            self.assertEqual(row.details['old_role'],'viewer')
            self.assertEqual(row.details['new_role'],'devops_engineer')
            self.assertEqual(row.details['target_uuid'],str(self.uid))
            self.assertEqual(row.details['reason'],self.kw['reason'])
            self.assertEqual(row.details['operator_metadata']['operator'],'test-operator')

    def test_inactive(self):
        with self.sessions.begin() as db: db.get(User,self.uid).is_active=False
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(self.state()[0],UserRole.VIEWER)

    def test_expected_role(self):
        with self.assertRaises(ValueError): self.apply(expected_role='admin')

    def test_invalid_uuid(self):
        with self.assertRaises(ValueError): self.apply(user_id='invalid')

    def test_parser_invalid_uuid(self):
        with self.assertRaises(SystemExit) as caught:
            main(['--user-id','invalid'])
        self.assertEqual(caught.exception.code,2)

    def test_foreign_project(self):
        with self.sessions.begin() as db:
            other=User(full_name='Other',email='other@example.invalid',hashed_password='fixture')
            db.add(other); db.flush()
            db.get(Project,self.pid).owner_id=other.id
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(self.state()[0],UserRole.VIEWER)

    def test_repeated_promotion(self):
        self.apply()
        with self.assertRaises(ValueError): self.apply()
        self.assertEqual(self.state()[3],1)

    def test_missing_reason(self):
        with self.assertRaises(ValueError): self.apply(reason='  ')

    def test_missing_confirmation(self):
        with self.assertRaises(ValueError): self.apply(confirm_user=None)

    def test_wrong_confirmation(self):
        with self.assertRaises(ValueError): self.apply(confirm_user=uuid4())

    def test_audit_failure_rolls_back(self):
        def fail(mapper,connection,target): target.action=None
        event.listen(AuditLog,'before_insert',fail)
        try:
            with self.assertRaises(IntegrityError): self.apply()
        finally: event.remove(AuditLog,'before_insert',fail)
        self.assertEqual(self.state(),(UserRole.VIEWER,'unchanged-fixture',self.uid,0))

    def test_http_authorization_unchanged(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.database.connection import get_db
        from app.core.security import create_access_token
        def database():
            with self.sessions() as db: yield db
        app.dependency_overrides[get_db]=database
        try:
            with TestClient(app) as client:
                headers={'Authorization':'Bearer '+create_access_token(self.uid)}
                self.assertEqual(client.get('/api/admin/users').status_code,401)
                self.assertEqual(client.get('/api/admin/users',headers=headers).status_code,403)
                self.assertEqual(client.post(f'/api/incidents/{uuid4()}/acknowledge',headers=headers).status_code,403)
                self.apply()
                self.assertEqual(client.get('/api/admin/users',headers=headers).status_code,403)
                self.assertFalse(any('promot' in route.path for route in app.routes))
        finally: app.dependency_overrides.clear()

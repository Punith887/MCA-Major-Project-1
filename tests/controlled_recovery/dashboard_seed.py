"""Seed only the disposable dashboard database; never used by production."""
import os
import json
import re
from pathlib import Path
from uuid import UUID
from urllib.parse import urlsplit

from sqlalchemy import select
from app.core.config import get_settings
from app.core.security import hash_password
from app.database.connection import SessionLocal
from app.models import User, Project, InfrastructureResource
from app.models.user import UserRole

s = get_settings()
url = urlsplit(s.database_url)
binding = json.loads(Path("/fixtures/binding").read_text())
assert s.environment == "test" and url.hostname == "db" and url.path == "/test"
assert re.fullmatch(r"phase12-[a-f0-9]{12}", binding["compose_project"])
rid, project = UUID(binding["resource_id"]), UUID(binding["project_id"])
runtime = binding["runtime_id"]
assert re.fullmatch(r"[a-f0-9]{64}", runtime)
assert rid == s.remediation_resource_id == s.minishop_demo_resource_id
assert runtime == s.remediation_runtime_id
password = os.environ["DEMO_LOGIN_PASSWORD"]
assert len(password) >= 32
with SessionLocal() as db:
    assert db.scalar(select(User).limit(1)) is None
    assert db.scalar(select(Project).limit(1)) is None
    user = User(full_name="Isolated Demo Operator", email="demo-operator@example.com",
                hashed_password=hash_password(password), role=UserRole.DEVOPS_ENGINEER)
    project_row = Project(id=project, name="Isolated MiniShop Recovery Demo",
                          description="Disposable test only; not production.", owner=user, environment="demo")
    resource = InfrastructureResource(id=rid, project=project_row,
        resource_name="minishop:"+runtime, resource_type="docker_container",
        prometheus_job="docker-containers", environment="demo")
    db.add(resource)
    db.commit()
print("Fresh isolated owner, project and MiniShop resource seeded.")


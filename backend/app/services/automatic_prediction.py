"""Opt-in automatic predictive monitoring for MiniShop."""

import re

from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User, UserRole


CONFIG = "predictive_monitor_config"
SUCCESS = "predictive_monitor_success"
FAILURE = "predictive_monitor_failure"

LEASE_KEY = 78123003


def latest(db, resource_id, actions):
    return db.scalar(
        select(AuditLog)
        .where(
            AuditLog.resource_id == str(resource_id),
            AuditLog.resource_type == "infrastructure_resource",
            AuditLog.action.in_(actions),
        )
        .order_by(AuditLog.id.desc())
        .limit(1)
    )


def authorized_resource(
    db, settings, resource_id, *, user_id=None, lock=False, require_configured=True
):
    if require_configured and settings.predictive_monitor_resource_id != resource_id:
        return None

    statement = (
        select(InfrastructureResource, User)
        .select_from(InfrastructureResource)
        .join(Project, InfrastructureResource.project_id == Project.id)
        .join(User, Project.owner_id == User.id)
        .where(
            InfrastructureResource.id == resource_id,
            InfrastructureResource.resource_type == "docker_container",
            InfrastructureResource.prometheus_job == "docker-containers",
            User.is_active.is_(True),
            User.role.in_([
                UserRole.ADMIN,
                UserRole.DEVOPS_ENGINEER,
            ]),
        )
        .execution_options(populate_existing=True)
    )

    if user_id is not None:
        statement = statement.where(User.id == user_id)

    if lock:
        statement = statement.with_for_update()

    row = db.execute(statement).one_or_none()

    if row is None:
        return None

    resource, owner = row

    if not re.fullmatch(
        r"minishop:[0-9a-f]{64}", resource.resource_name
    ):
        return None

    return resource, owner


def preferences(db, resource_id, owner_id):
    row = latest(db, resource_id, [CONFIG])

    enabled = bool(
        row
        and row.user_id == owner_id
        and isinstance(row.details, dict)
        and row.details.get("enabled") is True
    )

    return {"enabled": enabled}

from contextlib import contextmanager
from threading import Event, Lock, Thread
import logging
import time
from math import isfinite

from sqlalchemy import text

from ai_engine.predictive_engine import InsufficientDataError
from app.services.prediction_service import predict_minishop_metrics
from app.services.predictive_persistence import persist_predictive_alerts
from app.services.prometheus_service import PrometheusError
from app.services.http_detection_service import HttpRuntimeMismatch
from app.services.monitoring_lifecycle import require_current_runtime


log = logging.getLogger(__name__)


@contextmanager
def postgres_lease(engine):
    if engine.dialect.name != "postgresql":
        yield False
        return

    with engine.begin() as connection:
        acquired = connection.scalar(
            text("SELECT pg_try_advisory_xact_lock(:key)"),
            {"key": LEASE_KEY},
        )
        yield bool(acquired)


class AutomaticPredictor:
    def __init__(
        self, engine, sessions, source_factory, settings,
        *, lease=None, clock=time.time
    ):
        self.engine = engine
        self.sessions = sessions
        self.source_factory = source_factory
        self.settings = settings
        self.lease = lease or (lambda: postgres_lease(engine))
        self.clock = clock
        self.stopping = Event()
        self.cycle_lock = Lock()
        self.thread = None
        self.next_attempt = None

    def start(self):
        if not self.settings.predictive_monitor_enabled:
            return

        if self.settings.predictive_monitor_resource_id is None:
            return

        if self.thread is None:
            self.thread = Thread(
                target=self.run,
                name="predictive-monitor",
                daemon=True,
            )
            self.thread.start()

    def stop(self):
        self.stopping.set()

        if self.thread:
            self.thread.join(timeout=30)

    def run(self):
        while not self.stopping.is_set():
            retry_delay = 5

            try:
                self.tick()
            except Exception:
                log.warning("Predictive monitoring cycle unavailable")
                retry_delay = 60

            self.stopping.wait(retry_delay)

    def tick(self):
        if self.stopping.is_set():
            return

        if not self.settings.predictive_monitor_enabled:
            return

        resource_id = self.settings.predictive_monitor_resource_id

        if resource_id is None:
            return

        if not self.cycle_lock.acquire(blocking=False):
            return

        try:
            with self.lease() as acquired:
                if acquired and not self.stopping.is_set():
                    self.process(resource_id)
        finally:
            self.cycle_lock.release()

    def process(self, resource_id):
        with self.sessions() as db:
            authorized = authorized_resource(
                db, self.settings, resource_id
            )

            if authorized is None:
                return

            resource, owner = authorized
            owner_id = owner.id
            resource_name = resource.resource_name

            if not preferences(db, resource_id, owner_id)["enabled"]:
                return

            config = latest(db, resource_id, [CONFIG])

            if config is None:
                return

            from app.services.project_preferences import preferences as project_preferences
            revision, policy = project_preferences(db, resource.project_id)
            interval = max(self.settings.predictive_monitor_interval_seconds, policy.prediction_seconds)
            config_id = config.id
            if (self.next_attempt and self.next_attempt[:2] == (resource_id, (config_id, revision))
                    and self.clock() < self.next_attempt[2]):
                return

            last = latest(db, resource_id, [SUCCESS, FAILURE])

            if last and last.user_id == owner_id:
                details = last.details if isinstance(
                    last.details, dict
                ) else {}

                finished = details.get("finished_at", 0)

                if (
                    isinstance(finished, bool)
                    or not isinstance(finished, (int, float))
                    or not isfinite(finished)
                    or finished < 0
                    or finished > self.clock()
                ):
                    finished = 0

                if self.clock() < (
                    finished
                    + interval
                ):
                    return

        started = self.clock()
        self.next_attempt = (resource_id, (config_id, revision),
                             started + interval)
        source = None
        forecast = None
        error = None

        try:
            source = self.source_factory()
            require_current_runtime(resource_name, source)
            forecast = predict_minishop_metrics(source)

        except HttpRuntimeMismatch:
            error = "runtime_mismatch"

        except InsufficientDataError:
            error = "insufficient_telemetry"

        except PrometheusError:
            error = "telemetry_unavailable"

        except Exception:
            error = "prediction_unavailable"

        finally:
            if source is not None:
                try:
                    source.close()
                except Exception:
                    log.warning("Predictive telemetry cleanup failed")
                    if error is None:
                        error = "telemetry_cleanup_failed"

        if self.stopping.is_set():
            return

        with self.sessions() as db:
            try:
                authorized = authorized_resource(
                    db, self.settings, resource_id,
                    user_id=owner_id, lock=True
                )

                if authorized is None:
                    return

                resource, owner = authorized

                if resource.resource_name != resource_name:
                    return

                if self.stopping.is_set():
                    return

                if not preferences(
                    db, resource_id, owner_id
                )["enabled"]:
                    return

                current_config = latest(
                    db, resource_id, [CONFIG]
                )

                if (
                    current_config is None
                    or current_config.id != config_id
                ):
                    return

                result = None

                if error is None:
                    if resource_name != (
                        "minishop:" + forecast["container_id"]
                    ):
                        error = "runtime_mismatch"
                    else:
                        result = persist_predictive_alerts(
                            db, owner_id, resource_id, forecast
                        )

                if error == "runtime_mismatch":
                    prior = latest(db, resource_id, [SUCCESS, FAILURE])
                    if (prior and prior.action == FAILURE and prior.user_id == owner_id
                            and prior.details.get("error") == error
                            and prior.details.get("config_revision", config_id) == config_id):
                        return

                db.add(AuditLog(
                    user_id=owner_id,
                    action=SUCCESS if error is None else FAILURE,
                    resource_type="infrastructure_resource",
                    resource_id=str(resource_id),
                    details={
                        "actor_name": "Automatic predictor", "actor_kind": "worker",
                        "started_at": started,
                        "finished_at": self.clock(),
                        "result": result,
                        "error": error,
                        "config_revision": config_id,
                    },
                ))

                db.commit()

            except Exception:
                db.rollback()
                raise





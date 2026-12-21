"""Opt-in, sequential HTTP scheduler. Optional policy evaluation after durable detection."""
from contextlib import contextmanager
from minishop.structured_logging import configure_logging
from app.core.config import get_settings
from threading import Event, Lock, Thread
import time

from sqlalchemy import select, text, func

from app.models.audit_log import AuditLog
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User
from app.services.http_detection_service import detect_http_failure, HttpRuntimeMismatch
from app.services.prometheus_service import PrometheusError
from app.services.monitoring_lifecycle import require_current_runtime

CONFIG = "http_monitor_config"
SUCCESS = "http_monitor_success"
FAILURE = "http_monitor_failure"
LEASE_KEY = 78123002
log = configure_logging("backend", get_settings().environment, get_settings().log_file)


def latest(db, resource_id, actions):
    return db.scalar(select(AuditLog).where(
        AuditLog.resource_id == str(resource_id), AuditLog.action.in_(actions),
    ).order_by(AuditLog.id.desc()).limit(1))


def preferences(db, resource_id):
    row = latest(db, resource_id, [CONFIG])
    if not row:
        return {"enabled": False, "interval_seconds": 15}
    return {key: row.details[key] for key in ("enabled", "interval_seconds")}


def owned_resource(db, user, resource_id, *, lock=False):
    statement = select(InfrastructureResource).join(Project).where(
        InfrastructureResource.id == resource_id, Project.owner_id == user.id,
        InfrastructureResource.resource_type == "docker_container",
        InfrastructureResource.resource_name.like("minishop:%"),
    )
    return db.scalar(statement.with_for_update(of=InfrastructureResource) if lock else statement)


def monitor_status(db, resource, worker_enabled, now=None):
    now = time.time() if now is None else now
    config = preferences(db, resource.id)
    last = latest(db, resource.id, [SUCCESS, FAILURE])
    success = latest(db, resource.id, [SUCCESS])
    details = last.details if last else None
    supported = db.get_bind().dialect.name == "postgresql"
    fresh = bool(details and 0 <= now - details["finished_at"] <= config["interval_seconds"] + 60)
    state = "pause_unverified"
    config_entry = latest(db, resource.id, [CONFIG])
    if config["enabled"]:
        state = "unavailable" if not worker_enabled or not supported or not fresh else (
            "active" if last.action == SUCCESS else "degraded")
        if (details and details.get("error") == "runtime_mismatch"):
            state = "runtime_mismatch"
        elif (worker_enabled and supported and fresh and config_entry
              and details.get("config_revision") != config_entry.id):
            state = "awaiting_cycle"
    count = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action == "minishop_http_checkpoint", AuditLog.resource_id == str(resource.id),
        AuditLog.details["state"].as_string() == "detected",
    ))
    return {"resource_id": str(resource.id), "resource_name": resource.resource_name,
            **config, "state": state, "worker_enabled": worker_enabled,
            "worker_supported": supported, "worker_health": "responsive" if fresh and worker_enabled and supported else "unavailable",
            "last_attempt": details, "last_success_time": success.details["finished_at"] if success else None,
            "prometheus": ("healthy" if last.action == SUCCESS else (
                "unavailable" if details["error"] == "telemetry_unavailable" else "unknown")) if fresh and last else "unknown",
            "detected_incidents": count, "in_flight_pause_note": "Pause takes effect after any in-flight cycle."}


@contextmanager
def postgres_lease(engine):
    # Separate connection: the service owns commits on its own sessions. A
    # transaction-scoped lock releases automatically on connection loss/crash.
    if engine.dialect.name != "postgresql":
        yield False
        return
    with engine.begin() as connection:
        acquired = connection.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE_KEY})
        yield bool(acquired)


class AutomaticDetector:
    def __init__(self, engine, sessions, source_factory, *, lease=None, clock=time.time):
        self.engine, self.sessions, self.source_factory = engine, sessions, source_factory
        self.lease = lease or (lambda: postgres_lease(engine))
        self.clock = clock
        self.stopping = Event()
        self.cycle_lock = Lock()
        self.thread = None
        self.next_attempt = {}

    def start(self):
        if self.thread is None:
            self.thread = Thread(target=self.run, name="http-detector", daemon=True)
            self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.thread:
            self.thread.join(timeout=30)

    def run(self):
        while not self.stopping.is_set():
            try:
                self.tick()
            except Exception:
                # Never log exception strings containing connection credentials.
                log.warning("Automatic HTTP detection cycle unavailable")
            self.stopping.wait(1)

    def tick(self):
        if not self.cycle_lock.acquire(blocking=False):
            return
        try:
            with self.lease() as acquired:
                if not acquired:
                    return
                with self.sessions() as db:
                    resources = list(db.scalars(select(InfrastructureResource.id).where(
                        InfrastructureResource.resource_type == "docker_container",
                        InfrastructureResource.resource_name.like("minishop:%"),
                    )).all())
                for resource_id in resources:
                    if self.stopping.is_set():
                        break
                    self.process(resource_id)
        finally:
            self.cycle_lock.release()

    def process(self, resource_id):
        with self.sessions() as db:
            db.info["worker_actor"] = "Automatic HTTP detector"
            if db.get_bind().dialect.name == "postgresql":
                db.execute(text("SET LOCAL lock_timeout = '5s'"))
            resource = db.scalar(select(InfrastructureResource).where(
                InfrastructureResource.id == resource_id,
            ).with_for_update())
            if resource is None:
                return
            config = preferences(db, resource_id)
            config_entry = latest(db, resource_id, [CONFIG])
            if not config["enabled"] or config_entry is None:
                self.next_attempt.pop(resource_id, None)
                return
            config_id = config_entry.id
            revision, due = self.next_attempt.get(resource_id, (None, 0))
            if revision == config_id and self.clock() < due:
                return
            last = latest(db, resource_id, [SUCCESS, FAILURE])
            if last and self.clock() < last.details["finished_at"] + config["interval_seconds"]:
                return
            project = db.get(Project, resource.project_id)
            if project is None:
                return
            user = db.get(User, project.owner_id)
            if user is None or not user.is_active:
                return
            user_id = user.id
            started = self.clock()
            self.next_attempt[resource_id] = (config_id, started + config["interval_seconds"])
            source = None
            try:
                source = self.source_factory()
                require_current_runtime(resource.resource_name, source)
                result = detect_http_failure(db, user, resource_id, source)
                action, error = SUCCESS, None
            except Exception as exc:
                db.rollback()
                action, result = FAILURE, None
                error = "runtime_mismatch" if isinstance(exc, HttpRuntimeMismatch) else (
                    "telemetry_unavailable" if isinstance(exc, PrometheusError) else "detection_unavailable")
            finally:
                if source is not None:
                    source.close()
            # Retired runtimes are skipped without a failure event every interval.
            # A new configuration or a successful cycle permits a new transition event.
            if error == "runtime_mismatch":
                prior = latest(db, resource_id, [SUCCESS, FAILURE])
                if (prior and prior.action == FAILURE
                        and prior.details.get("error") == error
                        and prior.details.get("config_revision", config_id) == config_id):
                    return
            db.add(AuditLog(user_id=user_id, action=action, resource_type="infrastructure_resource",
                            resource_id=str(resource_id), details={"started_at": started,
                            "finished_at": self.clock(), "result": result, "error": error,
                            "config_revision": config_id}))
            db.commit()
            settings = get_settings()
            if (action == SUCCESS and result.get("incident_id")
                    and getattr(settings, "automatic_investigation_enabled", False)):
                try:
                    from app.services.investigation import submit
                    submit(self.sessions, user_id, result["incident_id"], settings)
                except Exception:
                    log.warning("Advisory submission unavailable")
            if settings.autonomous_recovery_enabled and resource_id == settings.remediation_resource_id:
                import asyncio
                from app.services.autonomous_recovery import consider
                asyncio.run(consider(db, user, resource, settings))

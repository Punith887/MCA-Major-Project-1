"""One opt-in, PostgreSQL-coordinated MiniShop Isolation Forest worker."""
from pathlib import Path
from threading import Event, Lock, Thread
import time

from sqlalchemy import select, text

from ai_engine.anomaly_detector import detect_anomalies, InsufficientMetricsError
from app.models.audit_log import AuditLog
from app.models.infrastructure_resource import InfrastructureResource
from app.models.project import Project
from app.models.user import User, UserRole
from app.services.anomaly_service import persist_anomalies
from app.services.automatic_detection import CONFIG, latest, log
from app.services.demonstration_mode import MODE
from app.services.http_detection_service import HttpRuntimeMismatch
from app.services.monitoring_lifecycle import require_current_runtime
from app.services.prometheus_service import PrometheusError

SUCCESS = "ml_monitor_success"
FAILURE = "ml_monitor_failure"
LEASE = 78123010
MAX_SAMPLES = 240


def memory_available(limit_mib):
    # Admission guard, leaving room for fitting and concurrent API traffic.
    root = Path("/sys/fs/cgroup")
    try:
        used = int((root / "memory.current").read_text())
        hard = (root / "memory.max").read_text().strip()
        ceiling = min(limit_mib * 2**20, int(hard))
        return used + 96 * 2**20 <= ceiling
    except (OSError, ValueError):
        return False


def binding(db, rid, lock=False):
    query = (select(InfrastructureResource.resource_name, Project.owner_id)
             .join(Project, Project.id == InfrastructureResource.project_id)
             .join(User, User.id == Project.owner_id)
             .where(InfrastructureResource.id == rid,
                    InfrastructureResource.resource_type == "docker_container",
                    InfrastructureResource.prometheus_job == "docker-containers",
                    User.is_active.is_(True),
                    User.role.in_([UserRole.ADMIN, UserRole.DEVOPS_ENGINEER])))
    row = db.execute(query.with_for_update() if lock else query).first()
    mode = latest(db, rid, [MODE])
    config = latest(db, rid, [CONFIG])
    if (row and mode and config and config.details["enabled"]
            and mode.details["requested_mode"] == "aiops" and not mode.details["restored"]
            and mode.details["config_revision"] == config.id):
        return row.resource_name, row.owner_id, mode.id
    return None


class AutomaticML:
    def __init__(self, sessions, source_factory, settings, clock=time.time):
        self.sessions, self.source_factory = sessions, source_factory
        self.settings, self.clock = settings, clock
        self.stopping = Event()
        self.lock = Lock()
        self.thread = Thread(target=self.run, name="ml-monitor", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.thread.join(timeout=30)

    def run(self):
        while not self.stopping.is_set():
            try:
                self.tick()
            except Exception:
                log.warning("Automatic ML cycle unavailable")
            self.stopping.wait(15)

    def tick(self):
        s = self.settings
        if not (s.auto_detector_enabled and s.ml_monitor_enabled and s.ml_monitor_resource_id):
            return
        if not self.lock.acquire(blocking=False):
            return
        try:
            with self.sessions() as db:
                db.info["worker_actor"] = "Automatic ML detector"
                if db.get_bind().dialect.name != "postgresql":
                    return
                db.execute(text("SET LOCAL lock_timeout = '5s'"))
                if db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LEASE}):
                    self.process(db, s.ml_monitor_resource_id)
        finally:
            self.lock.release()

    def process(self, db, rid):
        s = self.settings
        original = binding(db, rid)
        if not original:
            return
        name, uid, revision = original
        started = self.clock()
        last = latest(db, rid, [SUCCESS, FAILURE])
        if last:
            delay = s.ml_monitor_interval_seconds
            if last.details.get("anomalies_created"):
                delay = max(delay, s.ml_monitor_cooldown_seconds)
            if started < last.details["finished_at"] + delay:
                return
        previous = latest(db, rid, [SUCCESS])
        watermark = previous.details["sample_time"] if previous else 0
        details = {"started_at": started, "mode_revision": revision}
        error = None
        try:
            if not memory_available(s.ml_monitor_memory_mib):
                raise MemoryError
            source = self.source_factory()
            try:
                require_current_runtime(name, source)
                rows = source.query_container_history(
                    name, lookback_minutes=min(60, s.anomaly_lookback_minutes))[-MAX_SAMPLES:]
                if not rows or not 0 <= self.clock() - rows[-1].timestamp.timestamp() <= 60:
                    raise PrometheusError("Stale ML history")
                scored = detect_anomalies(
                    rows, minimum_samples=s.anomaly_minimum_samples,
                    contamination=s.anomaly_contamination, feature_names=("cpu_cores", "memory_bytes"))
                require_current_runtime(name, source)
            finally:
                source.close()
            details.update(sample_count=len(rows), sample_time=max(watermark, scored[-1].timestamp.timestamp()))
            scored = [item for item in scored if item.timestamp.timestamp() > watermark]
        except HttpRuntimeMismatch:
            error = "runtime_mismatch"
        except PrometheusError:
            error = "telemetry_unavailable"
        except InsufficientMetricsError:
            error = "insufficient_samples"
        except MemoryError:
            error = "memory_budget"
        except Exception:
            error = "inference_unavailable"

        # Lock only for the write, never across Prometheus I/O or model fitting.
        if self.stopping.is_set() or binding(db, rid, lock=True) != original:
            return
        details.update(finished_at=self.clock(), error=error)
        cycle = AuditLog(user_id=uid, resource_id=str(rid), resource_type="infrastructure_resource",
                         action=FAILURE if error else SUCCESS, details=details)
        if error:
            db.add(cycle)
            db.commit()
        else:
            created, opened = persist_anomalies(db, uid, db.get(InfrastructureResource, rid), scored, cycle=cycle)
            if opened and created and getattr(s, "automatic_investigation_enabled", False):
                try:
                    from app.services.investigation import submit
                    submit(self.sessions, uid, created[-1].incident_id, s)
                except Exception:
                    import logging
                    logging.getLogger(__name__).warning("ML advisory submission unavailable")

"""Only run inside the disposable Phase 10 PostgreSQL harness."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
import time
import unittest
from unittest.mock import patch

from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker
from test_postgres import engine, seed, IDENTITY
from ai_engine.anomaly_detector import MetricObservation, detect_anomalies
from ai_engine.predictive_engine import forecast_metric
from app.core.config import Settings
from app.models import (Anomaly, AuditLog, Incident, InfrastructureResource,
                        PredictiveAlert, PredictiveRiskState, User)
from app.services.anomaly_service import persist_anomalies
from app.services.automatic_ml import AutomaticML, SUCCESS, FAILURE
from app.services.automatic_detection import latest
from app.services.demonstration_mode import change_mode, MODE
from app.services.predictive_persistence import persist_predictive_alerts

sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)


def history(now):
    return [MetricObservation(datetime.fromtimestamp(now - (239-i)*15, timezone.utc),
                {"cpu_cores": 3.0 if i == 239 else .1 + (i % 13)/1000,
                 "memory_bytes": (500 if i == 239 else 32 + i % 7)*2**20})
            for i in range(240)]


def score(rows):
    return detect_anomalies(rows, minimum_samples=30, contamination=.05,
                            feature_names=("cpu_cores", "memory_bytes"))


class Phase10(unittest.TestCase):
    def setUp(self):
        self.uid, self.rid = seed()
        # Avoid rounding fractional seconds into the future on datetime conversion.
        self.now = int(time.time())
        self.identity = IDENTITY
        self.rows = history(self.now)
        self.settings = Settings(ml_monitor_resource_id=self.rid, auto_detector_enabled=True)
        self.worker = AutomaticML(sessions, lambda: self, self.settings, lambda: self.now)

    def query_container_metrics(self):
        return [{"service": "minishop", "container_id": self.identity}]

    def query_container_history(self, name, lookback_minutes):
        self.assertEqual(name, "minishop:" + IDENTITY)
        return self.rows

    def close(self):
        pass

    def mode(self, value):
        with sessions() as db:
            row = latest(db, self.rid, [MODE])
            change_mode(db, db.get(InfrastructureResource, self.rid, with_for_update=True),
                        db.get(User, self.uid), value, row.id if row else 0,
                        validate_enable=lambda resource: None)

    def count(self, model):
        with sessions() as db:
            return db.scalar(select(func.count()).select_from(model).where(model.resource_id == self.rid))

    def cycles(self):
        with sessions() as db:
            return list(db.scalars(select(AuditLog).where(AuditLog.resource_id == str(self.rid),
                                    AuditLog.action.in_([SUCCESS, FAILURE])).order_by(AuditLog.id)))

    def test_scheduler_start_stop(self):
        self.settings.ml_monitor_enabled = True
        self.mode("aiops")
        self.worker.start()
        try:
            for _ in range(100):
                if self.cycles():
                    break
                time.sleep(.05)
        finally:
            self.worker.stop()
        self.assertFalse(self.worker.thread.is_alive())
        self.assertEqual([c.action for c in self.cycles()], [SUCCESS])

    def test_mode_cooldown_and_worker_race(self):
        self.mode("aiops")
        self.worker.tick()
        self.assertFalse(self.cycles())
        self.settings.ml_monitor_enabled = True
        self.mode("manual")
        self.worker.tick()
        self.assertFalse(self.cycles())
        self.mode("aiops")
        barrier = Barrier(2)
        def tick():
            barrier.wait(5)
            AutomaticML(sessions, lambda: self, self.settings, lambda: self.now).tick()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: tick(), range(2)))
        self.assertEqual([c.action for c in self.cycles()], [SUCCESS], [c.details for c in self.cycles()])
        n = self.count(Anomaly)
        self.assertGreater(n, 0)
        self.assertEqual(self.count(Incident), 1)
        self.now += 301
        self.worker.tick()
        self.assertEqual(len(self.cycles()), 1)
        self.now += 600
        self.rows = history(self.now)
        self.worker.tick()
        self.assertEqual(len(self.cycles()), 2)
        self.assertEqual(self.count(Incident), 1)
        self.mode("restore")
        self.now += 901
        self.worker.tick()
        self.assertEqual(len(self.cycles()), 2)

    def test_guards(self):
        self.settings.ml_monitor_enabled = True
        self.mode("aiops")
        self.identity = "b"*64
        self.worker.tick()
        self.assertEqual(self.cycles()[-1].details["error"], "runtime_mismatch")
        self.now += 301
        with patch("app.services.automatic_ml.memory_available", return_value=False):
            self.worker.tick()
        self.assertEqual(self.cycles()[-1].details["error"], "memory_budget")
        self.identity = IDENTITY
        self.now += 301
        self.worker.tick()
        self.assertEqual(self.cycles()[-1].details["error"], "telemetry_unavailable")
        self.now += 301
        self.rows = history(self.now)
        with patch("app.services.automatic_ml.detect_anomalies",
                   side_effect=lambda rows, **kw: (self.mode("manual"), score(rows))[1]):
            self.worker.tick()
        self.assertEqual(len(self.cycles()), 3)
        self.assertEqual(self.count(Anomaly), 0)

    def test_concurrent_ml_replay(self):
        scored = score(self.rows)
        expected = sum(r.is_anomaly for r in scored)
        self.assertGreater(expected, 0)
        barrier = Barrier(4)
        def replay(_):
            with sessions() as db:
                resource = db.get(InfrastructureResource, self.rid)
                barrier.wait(timeout=10)
                created, incidents = persist_anomalies(db, self.uid, resource, scored)
                return len(created), incidents
        with ThreadPoolExecutor(4) as pool:
            self.assertCountEqual(pool.map(replay, range(4)), [(expected, 1)] + [(0, 0)]*3)
        self.assertEqual(self.count(Anomaly), expected)
        self.assertEqual(self.count(Incident), 1)

    def test_predictive_lifecycle(self):
        initial = datetime.now(timezone.utc) - timedelta(seconds=30)
        episodes = {}
        for i, (peak, outcome, risk, count) in enumerate([
            (50, "risk_cleared", "normal", 0), (80, "new_alert", "high", 2),
            (85, "duplicate_suppressed", "high", 2), (90, "risk_escalation", "critical", 4),
            (95, "duplicate_suppressed", "critical", 4), (40, "risk_cleared", "normal", 4),
            (85, "new_alert", "high", 6)]):
            at = initial + timedelta(seconds=i)
            stamps = [at - timedelta(minutes=59-j) for j in range(60)]
            values = [peak - (89-j)*.5 for j in range(60)] if peak >= 80 else [peak]*60
            payload = dict(source="minishop", container_id=IDENTITY, generated_at=at)
            for key in ("cpu", "memory"):
                payload[key] = forecast_metric(stamps, values, now=at)
            with sessions.begin() as db:
                result = persist_predictive_alerts(db, self.uid, self.rid, payload)
                self.assertEqual(result, dict(cpu=outcome, memory=outcome))
            self.assertEqual(self.count(PredictiveAlert), count)
            with sessions() as db:
                for key in ("cpu", "memory"):
                    state = db.get(PredictiveRiskState, (self.rid, key))
                    self.assertEqual(state.active_risk, risk)
                    if risk == "normal":
                        self.assertIsNone(state.episode_id)
                    elif i == 1:
                        self.assertIsNotNone(state.episode_id)
                        episodes[key] = state.episode_id
                    elif i == 6:
                        self.assertNotEqual(state.episode_id, episodes[key])
                    else:
                        self.assertEqual(state.episode_id, episodes[key])

    def test_sustained_profile(self):
        self.settings.ml_monitor_enabled = True
        self.mode("aiops")
        rss = []
        for i in range(120):
            self.now += 901
            self.rows = history(self.now)
            self.worker.tick()
            rss.append(int(Path("/proc/self/status").read_text().split("VmRSS:")[1].split()[0]))
        self.assertEqual([c.action for c in self.cycles()], [SUCCESS]*120, self.cycles()[0].details)
        peak = int(Path("/sys/fs/cgroup/memory.peak").read_text()) / 2**20
        growth = (sum(rss[-10:])-sum(rss[10:20])) / 10240
        print(f"120 cycles RSS max {max(rss)/1024:.1f} MiB, warm growth {growth:.1f} MiB, cgroup peak {peak:.1f} MiB")
        self.assertLess(growth, 32)
        self.assertLess(peak, 512)

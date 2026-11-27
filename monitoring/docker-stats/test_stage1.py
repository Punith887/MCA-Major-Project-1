"""No real Docker access. Run with unittest, outside backend pytest fixtures."""
import json
import os
import tempfile
import threading
import unittest

from broker import Handler, Policy, Server
from collector import Collector, cpu_percent
from transport import UnixConnection

A, B, C = "a" * 64, "b" * 64, "c" * 64


def record(cid=A, project="mca-major-project-1", service="backend", state="running", oneoff="False"):
    return {"Id": cid, "State": state, "Status": "Up (healthy)",
            "Labels": {"com.docker.compose.project": project,
                       "com.docker.compose.service": service,
                       "com.docker.compose.oneoff": oneoff,
                       "secret": "must-not-escape"}, "Mounts": ["private"]}


def raw_stats(total=100, system=1000):
    return {"cpu_stats": {"cpu_usage": {"total_usage": total},
                          "system_cpu_usage": system, "online_cpus": 2},
            "memory_stats": {"usage": 1000, "limit": 5000, "stats": {"inactive_file": 100}},
            "secret": "must-not-escape"}


class FakeEngine:
    def __init__(self):
        self.records = [record(), record(B, project="unrelated"), record(C, service="other")]
        self.calls = []
        self.fail = False

    def __call__(self, path):
        self.calls.append(path)
        if self.fail:
            raise OSError("sensitive upstream error")
        return self.records if "/containers/json?" in path else raw_stats()


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.now = 10
        self.policy = Policy("mca-major-project-1", self.engine, lambda: self.now)

    def test_scope_and_sanitized_inventory(self):
        code, rows = self.policy.handle("GET", "/containers")
        self.assertEqual(code, 200)
        self.assertEqual([x["id"] for x in rows], [A])
        self.assertNotIn("secret", json.dumps(rows))
        self.assertIn("com.docker.compose.project", self.engine.calls[0])
        self.assertIn("all=true", self.engine.calls[0])

    def test_all_six_services_and_oneoff_exclusion(self):
        from broker import SERVICES
        self.engine.records = [record(f"{i:064x}", service=s) for i, s in enumerate(sorted(SERVICES))]
        self.engine.records += [record(B, oneoff="True")]
        self.assertEqual(len(self.policy.discover()), 6)
        self.assertIn("minishop", {row["service"] for row in self.policy.discover()})

    def test_mutations_denied_without_engine_access(self):
        for method in ["POST", "PUT", "PATCH", "DELETE", "CONNECT", "HEAD", "OPTIONS", "TRACE"]:
            for path in ["/containers", "/stats/" + A, "/health", "/containers/create"]:
                with self.subTest(method=method, path=path):
                    self.assertEqual(self.policy.handle(method, path)[0], 405)
        self.assertEqual(self.engine.calls, [])

    def test_endpoint_allowlist_and_path_bypasses(self):
        paths = ["/version", "/info", "/events", "/images/json", "/containers/json",
                 "/containers?all=true", "/containers/", "//containers", "/%63ontainers",
                 "/v1.47/containers/json", "http://localhost/containers", "/containers/../containers",
                 "/stats/" + A + "?stream=true", "/stats/" + A + "/json",
                 "/stats/" + A[:12], "/stats/" + A.upper(), "/stats/%2e%2e",
                 "/containers/" + A + "/archive", "/containers/" + A + "/logs"]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.policy.handle("GET", path)[0], 403)
        self.assertEqual(self.engine.calls, [])

    def test_foreign_ids_denied(self):
        for cid in [B, C, "d" * 64]:
            self.assertEqual(self.policy.handle("GET", "/stats/" + cid)[0], 404)
        self.assertTrue(all("/stats?" not in x for x in self.engine.calls))

    def test_fixed_non_streaming_stats_and_sanitization(self):
        code, stats = self.policy.handle("GET", "/stats/" + A)
        self.assertEqual(code, 200)
        self.assertEqual(len(stats), 6)
        self.assertNotIn("secret", json.dumps(stats))
        self.assertEqual(self.engine.calls[-1], f"/v1.47/containers/{A}/stats?stream=false&one-shot=true")

    def test_cache_bound_restart_and_stopped_container(self):
        self.policy.discover()
        self.policy.discover()
        self.assertEqual(len(self.engine.calls), 1)
        self.now += 6
        self.engine.records = [record(B, state="exited")]
        self.assertEqual(self.policy.handle("GET", "/stats/" + A)[0], 404)
        self.assertEqual(self.policy.handle("GET", "/stats/" + B)[0], 409)

    def test_failed_refresh_clears_authorization(self):
        self.policy.discover()
        self.now += 6
        self.engine.fail = True
        with self.assertRaises(OSError):
            self.policy.handle("GET", "/stats/" + A)
        self.assertEqual(self.policy.inventory, {})

    def test_numeric_validation(self):
        for value in [float("nan"), float("inf"), -1, "secret", True]:
            def upstream(path):
                if "/containers/json?" in path:
                    return [record()]
                data = raw_stats()
                data["memory_stats"]["usage"] = value
                return data
            with self.assertRaises(ValueError):
                Policy("mca-major-project-1", upstream).handle("GET", "/stats/" + A)


class CollectorTests(unittest.TestCase):
    def test_cpu_formula_and_reset(self):
        old = {"cpu_total_ns": 100, "system_cpu_ns": 1000, "online_cpus": 2}
        new = {"cpu_total_ns": 200, "system_cpu_ns": 2000, "online_cpus": 2}
        self.assertEqual(cpu_percent(old, new), 20)
        self.assertIsNone(cpu_percent(None, new))
        self.assertIsNone(cpu_percent(new, old))
        self.assertIsNone(cpu_percent(old, old))

    def test_separate_series_and_no_stale_metrics_after_failure(self):
        engine = FakeEngine()
        engine.records = [record(f"{i:064x}", service=s) for i, s in enumerate(
            ["backend", "frontend", "postgres", "prometheus", "grafana"])]
        policy = Policy("mca-major-project-1", engine)
        collector = Collector(lambda path: policy.handle("GET", path)[1])
        collector.collect()
        body = collector.body.decode()
        self.assertEqual(body.count("aiops_container_memory_usage_bytes{"), 5)
        self.assertEqual(body.count("aiops_container_cpu_usage_seconds_total{"), 5)
        self.assertNotIn("aiops_container_cpu_percent{", body)
        collector.fetch = lambda path: (_ for _ in ()).throw(OSError())
        collector.collect()
        self.assertNotIn("memory_usage", collector.body.decode())
        self.assertIn("aiops_collector_up 0", collector.body.decode())
        self.assertEqual(collector.previous, {})

    def test_stopped_container_has_status_not_fake_usage(self):
        collector = Collector(lambda path: [{"id": A, "project": "mca-major-project-1",
            "service": "backend", "state": "exited", "health": "none"}])
        collector.collect()
        self.assertIn("aiops_container_running", collector.body.decode())
        self.assertNotIn("memory_usage", collector.body.decode())


@unittest.skipIf(os.name == "nt", "Unix HTTP integration runs in Linux validation container")
class UnixHTTPTests(unittest.TestCase):
    def test_wire_level_restrictions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = directory + "/test.sock"
            engine = FakeEngine()
            with Server(path, Handler) as server:
                server.policy = Policy("mca-major-project-1", engine)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    for method, endpoint, headers, expected in [
                        ("GET", "/containers", {}, 200),
                        ("GET", "/stats/" + B, {}, 404),
                        ("POST", "/containers", {}, 405),
                        ("GET", "/containers?all=true", {}, 403),
                        ("GET", "//containers", {}, 400),
                        ("GET", "/containers", {"Transfer-Encoding": "chunked"}, 400),
                        ("GET", "/containers", {"Content-Length": "1"}, 400),
                        ("GET", "/containers", {"Upgrade": "tcp"}, 400),
                    ]:
                        with self.subTest(method=method, endpoint=endpoint, headers=headers):
                            connection = UnixConnection(path)
                            connection.request(method, endpoint, headers=headers)
                            response = connection.getresponse()
                            self.assertEqual(response.status, expected)
                            self.assertNotIn(b"must-not-escape", response.read())
                            connection.close()
                finally:
                    server.shutdown()
                    thread.join()


if __name__ == "__main__":
    unittest.main(verbosity=2)

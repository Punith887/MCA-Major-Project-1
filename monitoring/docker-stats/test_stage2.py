"""Exporter HTTP surface, freshness and exposition; no real Engine access."""
import http.client
import http.server
import os
import threading
import time
import unittest
from unittest.mock import patch

from collector import Collector, Handler, exposition, listen_address


class Stage2Tests(unittest.TestCase):
    def test_explicit_network_opt_in(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(listen_address(), "127.0.0.1")
        with patch.dict(os.environ, {"METRICS_LISTEN_ADDRESS": "0.0.0.0"}):
            self.assertEqual(listen_address(), "0.0.0.0")
        with patch.dict(os.environ, {"METRICS_LISTEN_ADDRESS": "example.com"}):
            with self.assertRaises(ValueError):
                listen_address()

    def test_metric_types_and_units(self):
        body = exposition(["aiops_container_cpu_usage_seconds_total 1.25",
                           "aiops_container_memory_usage_bytes 1048576",
                           "aiops_container_sample_timestamp_seconds 1700000000"]).decode()
        self.assertIn("# TYPE aiops_container_cpu_usage_seconds_total counter", body)
        self.assertIn("# TYPE aiops_container_memory_usage_bytes gauge", body)
        self.assertIn("Unix timestamp in seconds", body)
        self.assertNotIn("cpu_percent", body)

    def test_http_never_forwards_requests_and_stale_cache_fails(self):
        def forbidden_fetch(_path):
            self.fail("HTTP request must not call broker")
        collector = Collector(forbidden_fetch)
        collector.last_cycle = time.monotonic()
        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.collector = collector
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for method, path, expected in [("GET", "/metrics", 200),
                                               ("GET", "/health", 200),
                                               ("GET", "/containers", 404),
                                               ("GET", "/stats/" + "a" * 64, 404),
                                               ("GET", "/metrics?path=/containers", 404),
                                               ("POST", "/containers/create", 501),
                                               ("DELETE", "/metrics", 501)]:
                    with self.subTest(method=method, path=path):
                        conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                        conn.request(method, path)
                        response = conn.getresponse()
                        self.assertEqual(response.status, expected)
                        response.read()
                        conn.close()
                collector.last_cycle = time.monotonic() - 76
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                conn.request("GET", "/metrics")
                response = conn.getresponse()
                self.assertEqual(response.status, 503)
                response.read()
                conn.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main(verbosity=2)

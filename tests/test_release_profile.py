"""Offline policy checks. No registry, daemon or adapter needed."""
import hashlib
import json
from pathlib import Path
import runpy
import tempfile
import unittest


class ProfileTest(unittest.TestCase):
    def test_closed_profile(self):
        profile = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                                     "deployment/gcp/release-ci.py"))["isolated_config"]
        entry = dict(repository="https://github.com/example/salon", commit="a"*40,
                     image="ghcr.io/example/salon@sha256:"+"b"*64,
                     service="salon", profile="isolated-http-v1")
        data = json.dumps(dict(entry, isolated="passed", health="passed", monitoring="passed")).encode()
        entry["validation"] = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            evidence = Path(folder) / entry["validation"]
            evidence.write_bytes(data)
            spec = profile(entry, folder)
            self.assertTrue(spec["networks"]["default"]["internal"])
            service = spec["services"]["application"]
            self.assertFalse({"command","volumes","build","ports","privileged"} & set(service))
            self.assertEqual(service["cap_drop"], ["ALL"])
            self.assertEqual(service["restart"], "no")
            for change in (dict(commit="c"*40), dict(validation="../bad"), dict(profile="shell")):
                with self.assertRaises(ValueError):
                    profile(dict(entry, **change), folder)
            evidence.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                profile(entry, folder)


if __name__ == "__main__":
    unittest.main()

"""Offline boundary checks for the protected catalog worker."""
import importlib.util
import os
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
from uuid import uuid4

spec = importlib.util.spec_from_file_location(
    "catalog_adapter", Path(__file__).resolve().parents[1] / "deployment/gcp/catalog_adapter.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class BoundaryTest(TestCase):
    def test_only_owned_internal_digest(self):
        pid = str(uuid4())
        service = "reports"
        repo = "https://github.com/example/reports"
        ref = "ghcr.io/example/reports@sha256:" + "a"*64
        candidate = dict(repository=repo, service=service, commit="b"*40, image=ref)
        job = dict(id=str(uuid4()), project_id=pid, status="running",
                   environment="staging", candidate=candidate)
        config = {"services": {"application": {"image": ref}}}
        with patch.dict(os.environ, CATALOG_PROJECT=pid, CATALOG_SERVICE=service,
                        CATALOG_REPOSITORY=repo), patch.object(adapter, "_docker") as docker, \
                patch.object(adapter, "_inspect") as inspect:
            for change in (dict(environment="production"), dict(project_id=str(uuid4())),
                           dict(status="queued"), dict(candidate=dict(candidate, service="other"))):
                with self.assertRaises(ValueError):
                    adapter.activate(dict(job, **change), config, lambda: True)
            inspect.assert_not_called()
            inspect.return_value = {"Internal": False}
            with self.assertRaises(ValueError):
                adapter.activate(job, config, lambda: True)
            inspect.side_effect = [{"Internal": True}, {"Config": {}, "RepoDigests": ["wrong"]}]
            with self.assertRaises(ValueError):
                adapter.activate(job, config, lambda: True)
            docker.assert_not_called()


if __name__ == "__main__":
    main()

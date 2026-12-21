"""Verify the fail-closed CLI contract without using credentials."""
import os
import runpy
import subprocess
from pathlib import Path
from unittest.mock import patch

verify = runpy.run_path(str(Path(__file__).resolve().parents[2] / "deployment/gcp/release-ci.py"))["verify_provenance"]
candidate = {"repository":"https://github.com/example/service", "commit":"a"*40,
             "image":"ghcr.io/example/service@sha256:"+"b"*64}


def test_binding_and_rejection():
    with patch.dict(os.environ, CATALOG_BUILD_WORKFLOW="build.yml",
                    CATALOG_REPOSITORY=candidate["repository"], RELEASE_TOKEN="test"):
        with patch("subprocess.run") as run:
            verify(candidate)
            args = run.call_args.args[0]
            assert args[args.index("--source-digest")+1] == candidate["commit"]
            assert "oci://"+candidate["image"] in args
            assert "example/service/.github/workflows/build.yml" in args
            assert "RELEASE_TOKEN" not in run.call_args.kwargs["env"]
            run.side_effect = subprocess.CalledProcessError(1, "gh")
            try:
                verify(candidate)
            except ValueError:
                pass
            else:
                raise AssertionError("Rejected provenance was accepted")


if __name__ == "__main__":
    test_binding_and_rejection()
    print("PASS attestation argument binding and failure handling")

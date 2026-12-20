"""Run in a protected staging CI job. Never supply executable paths from API data."""
import argparse
import os
import re
import subprocess
from uuid import UUID, uuid4

import httpx


def run(api, adapter, version=None):
    if version:
        key = str(uuid4())
        api.post("ci", json=dict(id=key, version=version, status="running")).raise_for_status()
    else:
        job = api.post("ci/claim").raise_for_status().json()
        if job is None:
            print("No authorized job")
            return
        if job["status"] != "rolling_back" or job["environment"] != "staging":
            raise ValueError("Unexpected job")
        key, version = str(UUID(job["id"])), job["version"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", version):
        raise ValueError("Invalid release")
    print("CI job", key, version, flush=True)
    env = {k: v for k, v in os.environ.items() if k != "RELEASE_TOKEN"}
    # Uncertain adapter exits/timeouts leave the job pending for operator reconciliation.
    code = subprocess.run([adapter, version], env=env, timeout=600, check=False).returncode
    state = "deployed" if code == 0 else "failed"
    result = api.post("ci", json=dict(id=key, version=version, status=state)).raise_for_status().json()
    if result["status"] != "verified":
        raise SystemExit("Release did not pass health verification")
    print("Verified", key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", help="Omit to claim one authorized rollback")
    options = parser.parse_args()
    url = httpx.URL(os.environ["RELEASE_API"])
    adapter = os.environ["STAGING_ADAPTER"]
    if url.scheme != "https" or not os.path.isabs(adapter):
        raise SystemExit("Require HTTPS management API and absolute staging adapter path")
    with httpx.Client(base_url=url, timeout=15, trust_env=False,
                      headers={"X-Release-Token": os.environ["RELEASE_TOKEN"]}) as client:
        run(client, adapter, options.version)

"""Run in a protected staging CI job. Never supply executable paths from API data."""
import argparse
import json
import hashlib
import os
import re
import subprocess
from pathlib import Path
from uuid import UUID, uuid4



def isolated_config(candidate, evidence_dir, registry="ghcr.io"):
    """Consume only protected CI evidence, never a Compose file from the repository."""
    digest = candidate["validation"]
    if not re.fullmatch("[a-f0-9]{64}", digest) or candidate["profile"] != "isolated-http-v1":
        raise ValueError("Unsupported validation profile")
    evidence = (Path(evidence_dir) / digest).read_bytes()
    if hashlib.sha256(evidence).hexdigest() != digest:
        raise ValueError("Invalid validation digest")
    source = {k: candidate[k] for k in ("repository", "commit", "image", "profile", "service")}
    if json.loads(evidence) != dict(source, isolated="passed", health="passed", monitoring="passed"):
        raise ValueError("Missing isolated checks or candidate mismatch")
    repo = candidate["repository"]
    if (not re.fullmatch(r"https://github[.]com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+", repo)
            or not re.fullmatch("[0-9a-f]{40}", candidate["commit"])
            or not re.fullmatch(re.escape(repo.lower().replace("https://github.com", registry))
                                + "@sha256:[a-f0-9]{64}", candidate["image"])):
        raise ValueError("Invalid source")
    return {"services": {"application": {
        "image": candidate["image"], "user": "1000:1000", "read_only": True,
        "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"],
        "cpus": 0.5, "mem_limit": "384m", "pids_limit": 64, "restart": "no",
        "tmpfs": ["/tmp:size=32m"], "expose": ["8012"],
        "environment": {"RELEASE_VERSION": candidate["commit"]},
        "healthcheck": {"test": ["CMD", "node", "-e",
            "fetch('http://127.0.0.1:8012/api/health').then(async r=>{"
            "if(!r.ok||(await r.json()).version!==process.env.RELEASE_VERSION)process.exit(1)})"],
            "interval": "10s", "timeout": "4s", "retries": 3}
    }}, "networks": {"default": {"internal": True}}}


def verify_provenance(candidate):
    """Fail closed before the protected worker starts a GHCR image."""
    repo = candidate["repository"].removeprefix("https://github.com/")
    workflow = os.getenv("CATALOG_BUILD_WORKFLOW", "")
    if (candidate["repository"] != os.getenv("CATALOG_REPOSITORY")
            or not re.fullmatch(r"[A-Za-z0-9_-]+[.]ya?ml", workflow)):
        raise ValueError("Unapproved build workflow")
    try:
        subprocess.run([
            "/usr/bin/gh", "attestation", "verify", "oci://" + candidate["image"],
            "--repo", repo, "--source-digest", candidate["commit"],
            "--signer-workflow", repo + "/.github/workflows/" + workflow,
            "--deny-self-hosted-runners",
        ], timeout=60, check=True, capture_output=True,
            env={key: os.environ[key] for key in ("PATH", "HOME", "GH_TOKEN", "DOCKER_CONFIG")
                 if key in os.environ})
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Build provenance unavailable or rejected") from exc


def run(api, adapter, version=None):
    candidate = None
    if version and os.getenv("CATALOG_SERVICE"):
        raise ValueError("Catalog requires an owner claim")
    if version:
        key = str(uuid4())
        api.post("ci", json=dict(id=key, version=version, status="running")).raise_for_status()
    else:
        job = api.post("ci/claim").raise_for_status().json()
        if job is None:
            print("No authorized job")
            return
        candidate = job.get("candidate")
        if job["status"] not in (("rolling_back","running") if candidate else ("rolling_back",)) or job["environment"] != "staging":
            raise ValueError("Unexpected job")
        key, version = str(UUID(job["id"])), job["version"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", version):
        raise ValueError("Invalid release")
    print("CI job", key, version, flush=True)
    env = {k: v for k, v in os.environ.items() if k not in ("RELEASE_TOKEN", "GH_TOKEN")}
    # Uncertain adapter exits/timeouts leave the job pending for operator reconciliation.
    if candidate:
        payload = json.dumps(candidate, separators=(",", ":"), ensure_ascii=False).encode()
        if hashlib.sha256(payload).hexdigest() != version:
            raise ValueError("Candidate mismatch")
        from catalog_adapter import activate
        registry = os.environ.get("CATALOG_REGISTRY", "ghcr.io")
        if registry not in ("ghcr.io", "127.0.0.1:15012"):
            raise ValueError("Unsupported registry")
        try:
            config = isolated_config(candidate, os.environ["VALIDATION_DIR"], registry)
            if registry == "ghcr.io":
                verify_provenance(candidate)
            def authorize():
                result = api.post(f"ci/{key}/authorize", params={"version": version})
                return result.status_code == 200 and result.json().get("authorized") is True
            activate(job, config, authorize)
            code = 0
        except (ValueError, FileNotFoundError) as exc:
            print("Candidate refused:", type(exc).__name__)
            code = 1
    else:
        if os.getenv("CATALOG_SERVICE") or not os.path.isabs(adapter):
            raise ValueError("Missing staging adapter")
        code = subprocess.run([adapter, version], env=env, timeout=600, check=False).returncode
    state = "deployed" if code == 0 else "failed"
    result = api.post("ci", json=dict(id=key, version=version, status=state)).raise_for_status().json()
    if result["status"] != "verified":
        raise SystemExit("Release did not pass health verification")
    print("Verified", key)


if __name__ == "__main__":
    import httpx

    parser = argparse.ArgumentParser()
    parser.add_argument("--version", help="Omit to claim one authorized rollback")
    options = parser.parse_args()
    url = httpx.URL(os.environ["RELEASE_API"])
    adapter = os.getenv("STAGING_ADAPTER", "")
    if url.scheme != "https" or (options.version and not os.path.isabs(adapter)):
        raise SystemExit("Require HTTPS management API and absolute staging adapter path")
    with httpx.Client(base_url=url, timeout=15, trust_env=False,
                      headers={"X-Release-Token": os.environ["RELEASE_TOKEN"]}) as client:
        run(client, adapter, options.version)

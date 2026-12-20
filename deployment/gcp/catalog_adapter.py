"""One protected Linux worker per internal staging network. No daemon API for CI or apps."""
import json
import os
import re
import subprocess
import time
from uuid import UUID


def _docker(*args):
    return subprocess.run(["/usr/bin/docker", *args], check=True, timeout=35,
                          capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}).stdout.strip()


def _inspect(kind, name):
    return json.loads(_docker(kind, "inspect", name))[0]


def activate(job, config, authorize):
    candidate = job["candidate"]
    service = os.environ["CATALOG_SERVICE"]
    if (not re.fullmatch("[a-z][a-z0-9-]{0,47}", service) or candidate["service"] != service
            or candidate["repository"] != os.environ["CATALOG_REPOSITORY"]
            or str(UUID(job["project_id"])) != os.environ["CATALOG_PROJECT"]
            or job["environment"] != "staging" or job["status"] not in ("running", "rolling_back")):
        raise ValueError("Unapproved staging target")
    slot = "staging-" + service
    network = "isolated-" + service
    if not _inspect("network", network)["Internal"]:
        raise ValueError("External network")
    version = candidate["commit"]
    ref = candidate["image"]
    spec = config["services"]["application"]
    # A separate trusted fetch step preloads the reviewed digest, never a mutable tag.
    if (not re.fullmatch(r"(ghcr[.]io|127[.]0[.]0[.]1:15012)/[a-z0-9_-]+/[a-z0-9_-]+@sha256:[a-f0-9]{64}", ref)
            or not re.fullmatch("[a-f0-9]{40}", version)):
        raise ValueError("Unpinned image")
    image = _inspect("image", ref)
    metadata = image["Config"]
    if (ref != spec["image"] or ref not in image["RepoDigests"] or metadata.get("Volumes")
            or (metadata.get("Labels") or {}).get("org.opencontainers.image.revision") != version):
        raise ValueError("Mismatch or unexpected volumes")
    label = "io.aiops.staging"
    owner = job["project_id"]
    old = _docker("ps", "-aq", "--no-trunc", "--filter", "name=^/" + slot + "$")
    if old:
        prior = _inspect("container", old)
        if (prior["Config"]["Labels"].get(label) != owner or prior["Name"] != "/" + slot
                or prior["HostConfig"]["NetworkMode"] != network):
            raise ValueError("Foreign slot")
    trial = slot + "-" + str(UUID(job["id"]))
    health = spec["healthcheck"]["test"][-1]
    # Require an exec-form image health check. No shell or commands accepted from API input.
    if (metadata.get("Healthcheck") or {}).get("Test") != ["CMD", "node", "-e", health]:
        raise ValueError("Unsupported health check")
    cid = _docker("run", "-d", "--init", "--pull=never", "--name", trial, "--network", network,
                  "--label", label + "=" + owner, "--user", "1000:1000", "--read-only",
                  "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "64",
                  "--cpus", "0.5", "--memory", "384m", "--restart=no", "--tmpfs", "/tmp:size=32m",
                  "--log-opt", "max-size=5m", "--log-opt", "max-file=2",
                  "-e", "RELEASE_VERSION=" + version, ref)
    switched = False
    try:
        for _ in range(45):
            state = _inspect("container", cid)
            if state["Image"] != image["Id"] or not state["State"]["Running"]:
                raise ValueError("Unexpected runtime")
            if state["State"]["Health"]["Status"] == "healthy":
                break
            time.sleep(1)
        else:
            raise ValueError("Readiness timeout")
        if not authorize():
            raise ValueError("Authorization revoked")
        if old:
            _docker("rename", old, slot + "-previous-" + old[:12])
        try:
            _docker("rename", cid, slot)
            switched = True
        except subprocess.CalledProcessError:
            if old:
                _docker("rename", old, slot)
            raise
    finally:
        if not switched:
            _docker("rm", "-f", cid)
    if old:
        _docker("stop", "--time", "10", old)

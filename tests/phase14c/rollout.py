"""GCP-only acceptance harness. Run from the isolated phase14c workspace."""
import hashlib
import json
import os
import runpy
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "deployment/gcp")
from catalog_adapter import _docker as docker

ci = runpy.run_path("deployment/gcp/release-ci.py")
registry = "127.0.0.1:15012"
repo = "punith887/mca-major-project-1"
network = "isolated-core-docs"
root = Path.cwd()
service = "core-docs"
work = root / "tests/phase14c"
evidence = root / "evidence"
evidence.mkdir(exist_ok=True, mode=0o700)
catalog = []


def read():
    for line in api.stdout:
        if line.startswith("RESULT "):
            return json.loads(line[7:])
    raise RuntimeError("API exited")


class Bridge:
    def post(self, path, params=None, json=None):
        import json as codec
        api.stdin.write(codec.dumps([path, params or {}, json]) + "\n")
        api.stdin.flush()
        self.status_code, self.data = read()
        return self

    def raise_for_status(self):
        assert self.status_code == 200, (self.status_code, self.data)
        return self

    def json(self):
        return self.data


def build(revision):
    tag = registry + "/" + repo + ":" + revision
    folder = root / revision
    health = ("fetch('http://127.0.0.1:8012/api/health').then(async r=>{"
              "if(!r.ok||(await r.json()).version!==process.env.RELEASE_VERSION)process.exit(1)})")
    (folder / "docs.js").write_bytes((work / "docs.js").read_bytes())
    (folder / "revision").write_text(revision)
    (folder / "Dockerfile").write_text(
        "FROM node:22.22.2-alpine\nCOPY docs.js revision release.md /\nUSER node\n"
        "LABEL org.opencontainers.image.revision=" + revision +
        "\nHEALTHCHECK --interval=3s --timeout=2s CMD " + json.dumps(["node","-e",health]) +
        '\nCMD ["node","/docs.js"]\n')
    subprocess.run(["/usr/bin/docker","build","--network=none","--pull=false","-t",tag,str(folder)],
                   check=True, timeout=120, stdout=subprocess.DEVNULL)
    docker("push",tag)
    ref = next(r for r in json.loads(docker("image","inspect",tag))[0]["RepoDigests"]
               if r.startswith(registry + "/" + repo + "@sha256:"))
    docker("pull",ref)
    trial = docker("run","-d","--rm","--network",network,"--read-only","--cap-drop","ALL",
                   "--security-opt","no-new-privileges","--memory","128m","--cpus",".25",
                   "-e","RELEASE_VERSION="+revision,ref)
    try:
        for _ in range(20):
            if json.loads(docker("inspect",trial))[0]["State"]["Health"]["Status"] == "healthy":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Health timeout")
        for _ in range(2):
            data = json.loads(docker("exec",trial,"node","-e",
                "fetch('http://127.0.0.1:8012/api/health').then(r=>r.text()).then(console.log)"))
            assert data["version"] == revision and data["container_id"] == trial[:12]
            time.sleep(1)
        assert docker("exec",trial,"node","-e","fetch('http://127.0.0.1:8012/').then(r=>r.text()).then(console.log)") == (folder/"release.md").read_text().strip()
    finally:
        docker("stop",trial)
    item = dict(service=service, name="Core documentation",repository="https://github.com/Punith887/MCA-Major-Project-1",
                commit=revision,image=ref,profile="isolated-http-v1")
    proof = json.dumps(dict(**{k:v for k,v in item.items() if k!="name"},
                            health="passed",monitoring="passed",isolated="passed")).encode()
    item["validation"] = hashlib.sha256(proof).hexdigest()
    (evidence/item["validation"]).write_bytes(proof)
    item = {k:item[k] for k in ("service","name","repository","commit","image","validation","profile")}
    print("Validated",ref,flush=True)
    catalog.append(item)


if __name__ == "__main__":
    assert root.name == "phase14c" and not docker("ps","-aq","--filter","name=^/staging-core-docs$")
    net = docker("network","create","--internal",network)
    owned = []
    try:
        reg = docker("run","--rm","-d","--memory","192m","--cpus",".4","--name","core14c-registry",
                     "-p","127.0.0.1:15012:5000","--pull=never","registry:2")
        try:
            for revision in ("4966b0bb276ddc1099d38352c9f5dbf3b9bb506e","788e5e58f4437580917cc7a87f42ded581550a7d"):
                build(revision)
        finally:
            docker("stop",reg)
        with subprocess.Popen(["/usr/bin/docker","run","--rm","-i","--network",network,
                "--cap-drop","ALL","--security-opt","no-new-privileges","--memory","512m","--cpus",".6",
                "-v",str(root/"backend")+":/check:ro","-v",str(work)+":/suite:ro",
                "-e","PYTHONPATH=/check:/check/tests:/app","--pull=never","aiops-phase14-backend:80fbd55",
                "python","/suite/release_api.py"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as api:
            api.stdin.write(json.dumps(catalog)+"\n")
            api.stdin.flush()
            pid = read()
            os.environ.update(CATALOG_SERVICE=service,CATALOG_REPOSITORY=catalog[0]["repository"],
                              CATALOG_PROJECT=pid,CATALOG_REGISTRY=registry,VALIDATION_DIR=str(evidence))
            bridge = Bridge()
            previous = {}
            for item in catalog:
                key = hashlib.sha256(json.dumps(item,separators=(",",":")).encode()).hexdigest()
                path = "catalog/"+key
                bridge.post(path+"/register").raise_for_status()
                job = bridge.post(path+"/deploy",previous).raise_for_status().json()
                previous = dict(expected=job["id"])
                owned.append(job["id"])
                ci["run"](bridge,"")
            bridge.post("releases/"+owned[0]+"/rollback",previous).raise_for_status()
            ci["run"](bridge,"")
            api.stdin.close()
    finally:
        if "pid" in globals():
            for cid in docker("ps","-aq","--filter","network="+network,"--filter","label=io.aiops.staging="+pid).split():
                docker("rm","-f",cid)
        docker("network","rm",net)

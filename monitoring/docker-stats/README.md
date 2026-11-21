# Phase G — Stage 1 Docker statistics

**Stage 2 is now available:** [Prometheus integration, validation and rollback](./STAGE2.md).
Use the three-file Compose invocation in that document to retain scraping. The
two-file commands below describe the preserved Stage 1 configuration (network-disabled
collector). The broker restrictions below continue to apply unchanged in Stage 2.

Stage 1 only. No Prometheus scrape, backend API, ML, React, schema or existing
service changes. The optional Compose override adds two services and a socket
volume. Existing networks and named volumes are preserved.

## Architecture and security boundary

Docker Engine Unix socket → reduced-data broker Unix socket → collector cache.
The collector serves Prometheus text on its own loopback port 9108. Both services
use `network_mode: none`; no Docker or collector ports are published. Stage 2
network/scrape integration requires separate approval.

The broker is not a general Docker proxy. It accepts only GET `/health`,
`/containers`, and `/stats/<full lowercase 64-character ID>`. All other methods,
paths, queries, bodies, transfer encodings and upgrades are denied. Only fixed
upstream GET inventory and non-streaming stats requests are constructed. Client
headers and paths are never forwarded. Inventory is filtered again locally even
if the daemon returns extra containers. Statistics require an authorized ID.

Scope is fixed to Compose project `mca-major-project-1`, services `backend`,
`frontend`, `postgres`, `prometheus`, `grafana`, excluding one-off containers.
Inventory authorization expires after five seconds and is cleared on refresh
failure. Container labels are immutable for an existing ID; replacement containers
are rediscovered. A daemon administrator able to create matching labels is outside
this boundary. Only selected identity/state fields and six numeric statistics
leave the broker; no arbitrary labels, environment, mounts, logs or inspect data.

Docker socket access remains highly privileged **inside the broker**. Read-only
bind mounting does not restrict Docker API methods. The application policy is the
restriction; a code-execution compromise of the broker would still endanger the
daemon. This is a small local-development boundary, not a formally audited proxy.
The broker uses UID 0 solely to access the daemon socket, with all Linux capabilities
dropped, no-new-privileges, read-only rootfs, no network and resource caps. The
collector uses UID/GID 10001, has no daemon socket, and mounts the broker socket
volume read-only. Socket permissions are 0660 with GID 10001. Only these two new
services receive the new volume.

Python uses only its standard library. The base is fixed to Python 3.13.9 on
Alpine 3.22 and its amd64 manifest digest in [Dockerfile](./Dockerfile). This is
not a claim of a vulnerability scan; future base upgrades should rerun the suite.
The built local image is `aiops-docker-stats:1.0.0`.

## Resource and metric contract

Each service: 48 MiB memory and equal memory+swap limit (no additional swap),
0.15 CPU, 16 PIDs, bounded two-file 1 MiB logs. The image needs no dependency
installation or compilation. Collection is sequential, with a 15-second pause
after each cycle and two-second socket timeouts. At five running containers,
normal collection uses one inventory plus five stats calls per cycle; health
checks can cause an additional inventory refresh. Inventory is capped at 20
authorized containers, responses at 2 MiB, and broker connections are serialized.

Metrics carry `project`, `service`, and full runtime `id` labels:

- `aiops_container_cpu_usage_seconds_total`: Engine cumulative CPU seconds.
- `aiops_container_cpu_percent`: delta CPU / delta system CPU × online CPUs × 100;
  one fully busy core is 100%, and multiple cores may exceed 100%.
- `aiops_container_memory_usage_bytes`: raw cgroup usage, including cache.
- `aiops_container_memory_working_set_bytes`: usage minus inactive file cache,
  clamped at zero, closer to Linux `docker stats` memory display.
- `aiops_container_memory_limit_bytes`: effective Engine limit. With no configured
  container limit this may be the Docker VM capacity, not Windows physical RAM.
- `aiops_container_running`, `aiops_container_info`,
  `aiops_container_collection_success`, `aiops_container_sample_timestamp_seconds`.
- `aiops_collector_up`, `aiops_collector_cycle_timestamp_seconds`.

CPU percentage needs two valid observations. Missing/reset counters omit that
percentage; they are not shown as zero. Failed/stopped containers expose status
without fabricated usage. Removed IDs lose cached baselines; new IDs warm up again.
Metric scrapes use an immutable cycle snapshot and never call Docker. Failure of
inventory replaces old metrics with collector failure. Health probes measure broker
inventory access and collector-loop liveness respectively; collector health alone
does not prove all five services were collected. Inspect collection-success and
freshness as well. No actual container is stopped/restarted to test these cases.

## Build and start (from repository root)

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --quiet
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml build docker-stats-broker
# Run the isolated security tests below BEFORE granting the broker its socket.
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml up -d --no-build --no-deps docker-stats-broker docker-stats-collector
```

The scoped startup command does not recreate existing services. Do not use an
unscoped `up`, `down`, or volume removal for this stage.

## Sequential validation

Run tests using the actual Linux image: Windows Python does not provide
`socketserver.UnixStreamServer`. No real Docker socket is mounted in tests.

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 48m --memory-swap 48m --cpus 0.5 --pids-limit 16 --tmpfs /tmp:rw,noexec,nosuid,size=4m --mount type=bind,source=C:/Users/Public/MCA-Major-Project-1/monitoring/docker-stats/test_stage1.py,target=/opt/stats/test_stage1.py,readonly aiops-docker-stats:1.0.0 python -B -m unittest -v test_stage1
# After startup and at least two collection cycles:
$foreignId = docker inspect aiops-cadvisor-test --format '{{.Id}}'
Get-Content -Raw monitoring/docker-stats/verify_live.py | docker exec -i mca-major-project-1-docker-stats-collector-1 python -B - $foreignId
docker stats --no-stream mca-major-project-1-docker-stats-broker-1 mca-major-project-1-docker-stats-collector-1
```

The live probe verifies denied operations using the restricted broker, not the
daemon socket. It verifies real CPU/RAM samples for all five services and denies
the existing cAdvisor ID. It does not change that container.

## Rollback

Stop only the new services; retain the image, files and socket volume for inspection:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml stop docker-stats-collector docker-stats-broker
```

Omit the override on future existing-stack commands. No original file, network,
database schema or existing volume requires restoration. Do not use `down -v`,
prune, or remove the cAdvisor experiment. Stopping Stage 1 is sufficient rollback;
no deletion is necessary.

## References

- [Docker Engine API v1.47](https://docs.docker.com/reference/api/engine/version/v1.47/)
- [Docker runtime resource constraints and security](https://docs.docker.com/engine/containers/run/)
- [Executed commands and results](./VALIDATION.md)

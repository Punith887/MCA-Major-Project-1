# Ubuntu 24.04 / GCP private testing

Prepared from baseline `94de738` on `deployment/gcp-linux`. No cloud deployment,
container startup, build, image pull, or fresh PostgreSQL migration was performed
during implementation. This is an initial private testing configuration.

## Configuration and behavior

Use the standalone [compose.gcp.yml](../../compose.gcp.yml). Do not combine it
with the existing Windows Compose files or historical prediction image overlays.
The Compose project name must remain `mca-major-project-1`: the container broker
and application queries use that scope. Do not override it with `-p` or
`COMPOSE_PROJECT_NAME`. GCP volumes have separate names from the Windows volumes.

`HOST_METRICS_PROVIDER` accepts exactly `windows-exporter` (application default)
and `node-exporter` (GCP configuration). The existing host API `job` and prediction
`source` fields identify the provider; frontend labels follow those fields. Until
the API returns a provider, the frontend uses the neutral label "Host".

Linux CPU is the average non-idle percentage across host CPUs. Linux memory is
`100 * (1 - MemAvailable / MemTotal)`, which includes reclaimable memory in the
available amount. Windows retains its existing free-physical-memory calculation.
These memory measures are not directly interchangeable. Missing or invalid data
still produces an unavailable response, never a fabricated zero.

Node Exporter enables only CPU and memory collectors, with host `/proc` and `/sys`
mounted read-only and explicit `--path.procfs` and `--path.sysfs`. It does not mount
the host root or Docker socket, use host networking, or publish a port. These two
collectors read host kernel statistics through those mounts. This deliberately
does not provide filesystem, network, or other host collectors. See the
[upstream container and collector documentation](https://github.com/prometheus/node_exporter#docker).
The Prometheus configuration has exactly one host target; adding multiple hosts
requires an instance-aware API because the existing range parser averages series.

Forecasting algorithms, Gemini integration, incident lifecycle, log implementation,
anomaly detection and predictive persistence are unchanged. Automatic detection
and MiniShop automatic predictive monitoring are initially disabled. AI Insights
uses `deterministic`, with an empty Gemini key. Log search is initially disabled;
container stdout retains bounded JSON logs. Loki/Alloy and Grafana are not included
in this initial stack. Existing local logging configurations remain untouched;
do not layer them onto GCP without reviewing startup commands and volume paths.
In particular, an override of the backend command can bypass Alembic migrations.

## Security review

- Only frontend `5173`, backend `8000`, and MiniShop `8011` are published, all on
  `127.0.0.1`. PostgreSQL, Prometheus, Node Exporter and container telemetry have
  no published ports. Data and monitoring networks are internal.
- The existing Docker broker was inspected: fixed project/service allowlist,
  GET-only health/inventory/stats endpoints, validated full container IDs,
  fail-closed cache refresh, bounded response size and timeouts, and reduced data
  that omits environment variables, mounts, logs and arbitrary labels. There is
  no generic Docker API forwarding. Its source was not changed.
- The broker alone receives the Docker socket, runs without network access, has
  dropped capabilities, no-new-privileges, a read-only root and strict limits.
  The unprivileged collector receives only the broker's Unix socket. **A read-only
  Docker socket mount does not make Docker access read-only**: compromise of the
  root broker remains a host compromise risk. Review this boundary before rollout.
  Broker integration tests require Unix sockets and are deferred to Ubuntu.
- All services have versioned image tags and CPU, memory and process limits.
  The broker base image already uses a digest. Other tags are version-pinned but
  not immutable digests; review vulnerabilities and resolve digests before rollout.
  The three GCP Dockerfiles mirror their local counterparts with specific base
  versions. Local Dockerfiles remain unchanged. The frontend retains the baseline
  Vite development server for localhost-only testing; public hosting is out of scope.
- PostgreSQL has only the capabilities its entrypoint needs to initialize an
  empty volume. Node Exporter has no added capabilities. Log rotation and a 7-day /
  2-GB Prometheus retention limit bound disk growth, but database sizing still needs
  monitoring. Service memory limits total about 3.5 GiB; allow OS and build headroom.

## Validation status

Passed locally: Compose parsing with synthetic credentials, assertions for private
ports/networks, project scope, resource limits, disabled providers/workers, host
procfs mount, broker network isolation and no backend command override; Git diff
whitespace checks; editor diagnostics reported no errors for inspected changes.
These checks do not establish Python/TypeScript runtime correctness.

The reusable [verify-config.ps1](verify-config.ps1) performs static checks without
starting Docker. Windows execution policy blocked running that script directly;
equivalent core checks were run inline successfully without changing the policy.
It never loads a real environment file or prints rendered secrets.

Python environment tooling was unavailable, Node/npm were not found on PATH, and
the frontend dependency directory was absent. VS Code discovered no matching tests.
No dependencies were installed. Python/React tests and TypeScript checking are
therefore deferred, not passed. New tests cover provider validation, Linux query
selection, invalid/missing samples, API provider propagation, forecasts, unavailable
targets, Windows/Linux chart labels and Linux prediction/alert/recommendation labels.
Existing Windows tests remain; the isolated recommendation test now explicitly
supplies its Windows label instead of relying on an implicit platform assumption.

## Remaining VM steps (require separate approval)

1. Prepare an Ubuntu 24.04 VM with Docker Engine and Compose v2. Keep inbound app,
   database and monitoring ports closed in GCP and host firewalls. Use an approved
   private SSH/IAP route. Do not run this stack alongside another stack with the
   same Compose project name.
2. Place the reviewed source on the VM. Copy [.env.example](.env.example) to root
   `.env.gcp`, restrict permissions to the operator, and set generated credentials.
   Use a URL-safe database password because it is interpolated into a URL. Do not
   print expanded Compose configuration containing real credentials. Keep Gemini
   credentials out until separately configured.
3. Validate configuration with `docker compose --env-file .env.gcp -f compose.gcp.yml config --quiet`.
   Review pinned images and resource limits against VM capacity. Run focused tests
   in an existing, provisioned environment before approved image builds:

   ```sh
   OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m pytest -q backend/tests/test_config.py backend/tests/test_prometheus_service.py backend/tests/test_linux_host.py backend/tests/test_api.py -k 'host or provider'
   cd frontend
   npm test -- --run src/tests/HostMetricChart.test.tsx src/tests/PredictiveAnalyticsPage.test.tsx --maxWorkers=1
   npx --no-install tsc --noEmit --incremental false
   ```

   Run the existing broker/collector security tests from
   [their README](../../monitoring/docker-stats/README.md) on Ubuntu, then relevant
   incident, Gemini, anomaly and predictive-persistence regressions as capacity permits.
4. Only after build/start approval, build the GCP images and start the standalone
   stack. The backend image copies all Alembic migrations and runs
   `alembic upgrade head && uvicorn ...`; migration failure prevents API startup.
   Verify a fresh database reaches revision `20261127_0006`, including predictive
   alerts and risk-state tables. Do not replace migrations with `create_all`.
5. Verify exporter metrics against VM `/proc/stat` and `/proc/meminfo`. Confirm
   Prometheus target health and successful collector scrapes from within the private
   network. Check that only loopback application ports are published. Validate
   CPU/memory charts and wait for at least 30 valid minutes (preferably 60) before
   checking forecasts. Missing history should return a clear 503 response.
6. Access the UI through SSH local forwarding for ports 5173 and 8000 (optionally
   8011 for MiniShop), then open `http://localhost:5173`. The frontend API URL and
   backend CORS settings assume these localhost ports. Keep Prometheus unpublished;
   inspect it from inside the stack when needed.
7. Verify authentication, container resource registration, on-demand forecasts,
   incident behavior and persisted predictive tables. Enable automatic monitoring,
   Gemini or log search only as separate reviewed configuration changes. Automatic
   prediction remains MiniShop-specific; this change does not expand it to hosts.

No commits, pushes, merges or deployment are part of this implementation.

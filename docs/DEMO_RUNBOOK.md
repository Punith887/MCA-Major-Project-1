> **Verified deployment update — 22 November 2026:** The approved MiniShop-only
> replacement is complete using the previously tested image. Current container:
> `d016fb5e516e0890a52dafb89d46f5b97e23ea9dc300882cadbc597c7693c484`.
> Health, three products, cart, simulated INR 999 checkout, and empty cart passed.
> Prometheus MiniShop target is UP; cart/checkout HTTP 200 counters are present.
> Fresh CPU/RAM samples carry the new ID (observed CPU 0.31465%, working set
> 33,439,744 bytes; sample age about 16 seconds). These are point-in-time readings.
> Private secret mount, loopback control listener, dedicated network, hardening,
> 0.5 CPU / 256 MiB limits and rollback image are preserved. Other seven container
> IDs, start times and mounts are unchanged. All four historical table fingerprints
> still match. Demo is unarmed and demo HTTP 500 counter is zero. No intentional
> fault was triggered. Registration awaits existing-owner authentication; no
> account or token was created. Earlier deployment-pending and live-scrape-failure
> statements below are superseded by this update. HTTP incident detection and
> automatic recovery remain unfinished. Execution stopped before fault testing.

# Tuesday demo runbook — current reduced scope

Updated 22 November 2026. Full autonomous recovery demo is BLOCKED. See
[readiness](DEMO_READINESS.md). Use only verified features; do not present the
existing simulation as successful automatic recovery.

## Startup and health

From `D:/Projects/MCA-Major-Project-1`, start Docker Desktop using its normal UI.
Inspect existing containers before starting anything:

```powershell
docker ps -a --format '{{.Names}} {{.Status}}'
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8011/health
Invoke-RestMethod http://127.0.0.1:8011/api/products
Invoke-RestMethod http://127.0.0.1:9090/-/healthy
```

If the existing project containers are stopped, start those existing containers
without recreating them, database first:

```powershell
docker start mca-major-project-1-postgres-1
# Wait for PostgreSQL to report healthy before starting backend.
docker start mca-major-project-1-backend-1 mca-major-project-1-minishop-1 mca-major-project-1-docker-stats-broker-1 mca-major-project-1-docker-stats-collector-1 mca-major-project-1-prometheus-1 mca-major-project-1-grafana-1 mca-major-project-1-frontend-1
```

Missing containers require inspection, not a blanket Compose recreation.
Dashboard: http://localhost:5173 ; MiniShop: http://127.0.0.1:8011 ;
Prometheus: http://127.0.0.1:9090 ; Grafana: http://127.0.0.1:3000 .
Sign in with the existing project-owner account. Never show credentials on screen.

## Required preflight before full demo

1. Approve and deploy the tested MiniShop-only fixes with the existing secret mount
   and bindings. No other service should be recreated. Retained image and backups:
   [rollback guide](ROLLBACK_GUIDE.md).
2. Wait for MiniShop health and Prometheus `up{job="minishop"}` to equal 1.
3. Discover current full container ID with `docker ps --no-trunc`.
4. On Monitoring, select project `45510371-1aaa-4e16-bc48-edb0713ff21c` and MiniShop.
   Register only if the current runtime is absent. The supported owner-authenticated
   endpoint is `POST /api/monitoring/container-resources` with project_id and
   service `minishop`. Never edit the historical resource.
5. Verify historical resource cff7c055-2434-410a-a90f-0090efd742ee, three anomalies,
   incident b908e2ec-03b8-42b6-8d6e-bd745afeb243 (LOW/OPEN), and audit rows remain unchanged.
6. HTTP incident integration, ON/OFF and verified recovery still require implementation
   and testing. Until then use the reduced flow below.

## Five-minute reduced presentation

- 0:00–0:40: Open dashboard and explain monitoring, ML detection and incident workflow.
- 0:40–1:40: Open MiniShop on the laptop; show three products, add one, simulate checkout.
- 1:40–2:40: Show live container CPU/RAM on Monitoring. Show HTTP request counts only
  after the scrape fix is deployed and fresh data is confirmed. Otherwise disclose
  the scrape issue; do not display stale numbers as current measurements.
- 2:40–3:40: Show existing historical anomalies and linked LOW/OPEN incident after
  owner login. Explain that these are prior CPU/RAM Isolation Forest results.
- 3:40–4:30: Explain incident evidence and existing approval-controlled simulation.
  Do not approve or resolve the historical incident merely for presentation.
- 4:30–5:00: Explain the private one-shot demo design and candidly identify automatic
  recovery as unfinished. Do not trigger an unintegrated fault during this reduced demo.

Phone access is unavailable on loopback. Obtain approval for an isolated MiniShop-only
LAN path and test a phone before adding it to the presentation. Never expose control,
database, Docker, or monitoring administration ports.

## Controlled fault and emergency disable

Live activation is withheld until scrape health, registration and emergency disable
are verified. The protected sequence is status ? activate once ? probe once (expected
500) ? probe once (expected 200) ? status unarmed. Never retry a lost activation/probe
response blindly. Allow the 60-second cooldown. Keep the secret inside the container.

Emergency disable, without displaying the token:

```powershell
docker exec mca-major-project-1-minishop-1 python -c "from pathlib import Path; import urllib.request; token=Path('/run/secrets/minishop_demo').read_text().strip(); request=urllib.request.Request('http://127.0.0.1:9110/demo/disable',data=b'',headers={'Authorization':'Bearer '+token},method='POST'); print(urllib.request.urlopen(request,timeout=3).read().decode())"
```

In the old running image, rate exhaustion can block disable; cease control requests
and allow the 60-second TTL to expire. The tested new image removes this defect.
Normal shopping is independent of the synthetic probe.

AIOps ON/OFF procedure: unavailable, not implemented. Recovery success and
before/after timing must not be claimed. A healthy second probe demonstrates
one-shot consumption, not repair by an autonomous action.

## Troubleshooting, shutdown and backup presentation

- Login blocked: use the existing owner account; do not create a replacement owner
  or manufacture an access token. Registration is pending until valid login.
- MiniShop target down: current known histogram bug; deploy the tested image only
  with replacement approval, then recheck scrape health.
- Collector unhealthy: inspect health history and metric sample age; it recovered
  without intervention during this session. Never substitute zeros for missing data.
- Windows host charts unavailable: Windows Exporter is down; show container metrics.
- Prefer leaving the verified stack running before the presentation. If shutdown is
  needed, save presentation evidence and use Docker Desktop's normal Stop controls
  for this project. Do not delete containers or volumes and do not run down -v.
- Backup presentation: use the working local shopping flow, architecture description,
  and accurately dated test results. Capture screenshots of real authenticated
  monitoring/history once login is available; no screenshots were captured here.

## Phase 5: controlled GCP HTTP probe (source-prepared, not deployed)

This section describes the new opt-in controls, not a live verification result. Earlier deployment observations above are historical. No Phase 5 tests, builds, migrations or deployments were executed. Existing Phase 1–4 safeguards remain in place; container restart remains disabled.

### Provisioning gates

- In a later authorized rollout, layer [the demo overlay](../compose.gcp-demo.yml) after [the GCP base](../compose.gcp.yml) and [HTTP overlay](../compose.gcp-http.yml). Keep `GCP_DEMO_ENABLED=false` until ready. The HTTP overlay supplies the existing `minishop_demo` secret; backend receives the same file. Use an external secret of 32–128 printable ASCII bytes, optional trailing newline, readable only by the application UID. Never put it in the frontend, request body, command line or repository.
- Provision external volume `gcp_demo_socket`, owner 10001:10001 and directory mode 0700. MiniShop writes a mode-0600 Unix socket; backend mounts this volume read-only. Do not share it with other services or concurrent MiniShop writers. No TCP demo port is published or added: the original control listener remains container-loopback-only. The opt-in socket is fixed at `/run/minishop-demo/control.sock`.
- Use one MiniShop process. Keep checkout faults disabled. This path uses only `/demo/activate`, `/demo/probe`, `/demo/disable`, and `/demo/status`; it never touches carts, orders, host settings, Docker or customer records. Each arm expires after 60 seconds or is consumed by one probe; activation cooldown and the private 30-request/minute limit are retained. Authenticated Stop bypasses that rate limit.
- Register the actual full MiniShop runtime under the operator-owned project, then set `GCP_DEMO_RESOURCE_ID` to that resource UUID. Resource ownership plus Admin/DevOps role is required for control. Fresh runtime and HTTP telemetry are required except for Stop. `GCP_DEMO_EMERGENCY_DISABLED=true` blocks new activity but leaves Stop available; existing project/global remediation emergency safeguards also block arm/probe. No roles are promoted or authorization rules relaxed.
- PostgreSQL is required to verify a paused worker and run automatic detection. Enable the existing global HTTP worker only through its approved configuration. Confirm the current runtime and zero-counter baseline are scraped before proceeding. Validate the merged configuration and Unix-socket interoperability with the exact release images in the later authorized validation session.

### Demonstration sequence

1. Open Monitoring and choose the bound MiniShop resource. Select **Manual DevOps** and wait for verified `paused`, not `pausing` or `pause_unverified`. Record the original detector configuration for later restoration. Telemetry continues in both modes.
2. Use **Establish baseline / detect manually** before the first fault. This reuses the existing HTTP detector; it may legitimately detect an earlier unconsumed counter delta. Never label historical evidence as a new demonstration result.
3. **Arm for 60 seconds**, then **Send one probe**. Expect an actual private HTTP 500 only while armed. A 200 means no fault was generated; errors/timeouts mean outcome unconfirmed. Do not repeatedly retry an uncertain activation. The shopping endpoint remains healthy and customer state is untouched.
4. Wait for the next fresh Prometheus scrape, then detect manually. Show the returned checkpoint, counter/sample timestamp and actual incident UUID. The detector deduplicates counter deltas; unchanged or baseline results are not incidents. Use the existing Incidents view for stored evidence.
5. **Stop fault**, wait for a scrape newer than the confirmed Stop, then **Verify probe recovery**. Verification requires disarmed status, an actual successful private probe, HTTP 200 from shopping health, and fresh same-runtime telemetry after the latest Stop. Missing telemetry, failed health, or any intervening arm/probe leaves recovery unverified until stopped again. This is point-in-time probe recovery, not checkout verification or incident resolution.
6. After the existing cooldown, select **Intelligent AIOps** and wait for a verified `active` cycle. Repeat arm/probe, then wait for the configured automatic detection interval plus scrape delay. Do not press manual detection during this comparison: it would consume the same counter delta. Refresh recorded status and show the actual new incident, if one was persisted.
7. Follow the existing AI Insights and Operations links for authorized incident-specific evidence. Insights remain advisory; an HTTP-only incident may have no linked anomaly measurements and correctly return deterministic `no_evidence`. Do not fabricate AI output or claim cloud generation happened. Remediation views show actual proposals/executions and their dry-run/read-only/preparation mode; an empty history means no execution. Stop/expiry is not a container restart or an automatic incident resolution.
8. Stop and verify again, then restore the original detector configuration using the existing revision/conflict-protected control. Retain audit rows (`demo_fault_requested`, `demo_fault_observed`, `demo_fault_stopped`) and detector evidence. Failed confirmation is not successful execution.

### Emergency stop and rollback

Use authenticated **Stop fault** even if telemetry is unavailable or the backend demo flag is disabled. If backend/database/control transport is unavailable, the existing operator-only loopback `/demo/disable` remains the fallback; otherwise wait out the maximum 60-second arm expiry. In-flight requests can complete, so re-read status before declaring stopped. No unbounded traffic generator is installed.

For rollback, disable new activity, stop the probe, verify when telemetry permits, and restore detector preferences without overwriting conflicting changes. Set `GCP_DEMO_ENABLED=false` and remove the optional demo overlay during the authorized configuration rollback. Preserve database/audit history, secret files and external volumes. Recreated writers require fresh logging stream IDs and full-runtime rebinding under the Phase 4 procedure. Never use container restart as remediation, expose port 9110, or weaken emergency/ownership checks to make the demo work.

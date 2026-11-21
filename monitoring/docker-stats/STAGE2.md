# Phase G — Stage 2: Prometheus integration

Completed 2026-11-19. Scope stops at Prometheus; backend, ML, React, database and
incident code are unchanged. No commit or push. The cAdvisor experiment is untouched.

## Changes and trust boundary

The collector alone joins the existing Compose monitoring network and opts into
listening on 0.0.0.0:9108 inside its container. There is **no host port mapping**,
no host networking and no new network or volume. Prometheus reaches it by service
DNS. Other members of that network can also read these metrics; this is not a
Prometheus-only ACL. No TLS/auth was added to this local Docker-network path.
The Windows/public network has no published collector endpoint.

The broker remains network_mode none, unchanged image aiops-docker-stats:1.0.0,
unchanged code and unchanged live container. It has no TCP sockets. Its socket
volume is mounted read-only in the unprivileged collector; the collector has no
Docker socket. Both retain read-only rootfs, all capabilities dropped,
no-new-privileges, 48 MiB memory/swap limits, 0.15 CPU and 16-PID bounds.

The metrics HTTP server serves cached metrics/health only. It does not forward
HTTP paths, methods, queries or bodies to the broker. Tests verify that attempts
to invoke /containers, /stats, POST and DELETE through this server never call the
broker. Even code executing inside the collector is constrained by the separate
broker's method, endpoint and Compose-label allowlist. A compromise of the broker
itself still endangers the daemon: the raw Docker socket is highly privileged,
and a :ro mount is not API authorization. This residual Stage 1 trust boundary
has not been weakened or presented as a formally audited security boundary.

The dedicated job docker-containers scrapes every 15 seconds with a 5-second
timeout and 500-sample limit (five containers currently generate approximately
52 samples). The three original jobs and global settings are unchanged. Prometheus
was hot-reloaded (HTTP 200), not restarted. Only the collector was rebuilt and
recreated, as image aiops-docker-stats:1.1.0, using the existing pinned Python base.

## Files changed in Stage 2

| File | Change |
|---|---|
| [collector.py](./collector.py) | Explicit network-bind opt-in; HELP/TYPE metadata with units |
| [compose.stage2.yml](./compose.stage2.yml) | New optional collector-only overlay; no broker changes |
| [prometheus.yml](../prometheus/prometheus.yml) | Append only docker-containers scrape job |
| [test_stage2.py](./test_stage2.py) | Three tests for binding, metadata, HTTP isolation and stale cache |
| [verify_prometheus.ps1](./verify_prometheus.ps1) | Reusable identity, values, freshness and history checks |
| [README.md](./README.md) | Link to current Stage 2 operations; Stage 1 instructions retained |
| [STAGE2.md](./STAGE2.md) | This results/operations/rollback record |

Stage 1 files were already untracked when Stage 2 started; they were preserved.
The original [VALIDATION.md](./VALIDATION.md) remains the historical Stage 1 record.
The referenced frontend .dockerignore was not changed.

## Verification results

- Review completed before edits: Stage 1 README, validation record, broker,
  transport, collector endpoint, Compose override and original Prometheus config.
- 16 Linux tests passed, no skips, in 1.101 seconds: all 13 Stage 1 tests plus
  three Stage 2 tests. Tests ran before deployment, without Docker access/networking.
- Compose config validation passed; merged-config comparison proves only the
  collector definition changed. All network/volume definitions preserved.
- promtool check config passed; promtool check metrics passed against the live
  response from inside the Prometheus container.
- Prometheus target UP, collector success 1, five successful per-container
  collections, all numeric series finite and nonnegative.
- Project/service/full-ID labels match live Engine Compose identities for exactly
  backend, frontend, postgres, prometheus and grafana. No cAdvisor/unrelated service
  leaked into the new job.
- Source timestamp histories advance for every service, independently of scrape
  timestamps. Freshness query showed approximately 14 seconds of age.
- Live broker denial probe passed again (mutating methods, raw Docker paths,
  streaming-query bypass, cAdvisor ID); collector still has no raw socket.
- All 22 live/stopped container records compared to pre-change snapshot: only the
  collector changed. Other 21 retain IDs, start times, restart counts, mounts and
  network attachments. No existing volume or data was removed.
- Broker and collector healthy. Resource snapshot: broker 14.83 MiB/0.02% CPU;
  collector 11.65 MiB/0.02% CPU. Snapshots are not a soak/load test.
- Existing target states: aiops-backend UP, prometheus UP, windows-exporter DOWN
  (unchanged optional unavailable host exporter).
- Editor diagnostics: no errors. Backend/frontend suites were not rerun because
  their code and configuration were not changed. No claim of backend/ML integration.

### Real Prometheus sample

| Service | CPU percent | Raw RAM bytes | Working set bytes | Collection age seconds |
|---|---:|---:|---:|---:|
| backend | 2.3761 | 225820672 | 208441344 | 14.169 |
| frontend | 0.2775 | 162553856 | 142004224 | 14.2683 |
| postgres | 2.1437 | 41705472 | 39464960 | 13.9695 |
| prometheus | 0.8414 | 189243392 | 128802816 | 14.0806 |
| grafana | 2.9358 | 245010432 | 198254592 | 14.0687 |

CPU percent uses the Engine delta formula: one fully used core is 100%; multiple
cores may exceed 100%. CPU counter units are seconds. rate(counter[2m]) returns
CPU-seconds per second (cores). The interval percentage and two-minute rate use
different observation windows and need not agree at a particular instant.
RAM is bytes; divide by 1048576 for MiB. Raw memory includes cache; working set
subtracts inactive file cache. Effective memory limit can equal VM memory when
containers have no explicit limit, so it is not Windows physical RAM.

The service label is the stable Compose service identity and project disambiguates
the stack. Full container id distinguishes replacements/counter resets; a restart
or replacement may need two observations before CPU percentage becomes available.
Never treat scrape up alone as proof that all containers have fresh data. Check
collection_success and time() - sample_timestamp_seconds, plus expected service
presence. No fake samples were injected and no workload was deliberately stressed.

## Commands for operating Stage 2

Run sequentially from repository root:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml config --quiet
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml build docker-stats-collector
# Run the isolated unit command recorded below before deploying a changed image.
docker exec mca-major-project-1-prometheus-1 promtool check config /etc/prometheus/prometheus.yml
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml up -d --no-build --no-deps docker-stats-collector
Invoke-WebRequest -Method Post http://127.0.0.1:9090/-/reload -UseBasicParsing
# Allow at least two scrapes/collection cycles before history verification.
powershell -NoProfile -ExecutionPolicy Bypass -File monitoring/docker-stats/verify_prometheus.ps1
```

The execution-policy override is process-only; machine/user policy was not changed.
Compose !reset removes the Stage 1 network_mode field only for the collector;
validated with installed Compose v5.6.1. All three files are needed for Stage 2.

Useful PromQL (local Prometheus at http://localhost:9090):

```promql
up{job="docker-containers"}
aiops_container_cpu_percent{job="docker-containers"}
rate(aiops_container_cpu_usage_seconds_total{job="docker-containers"}[2m])
aiops_container_memory_usage_bytes{job="docker-containers"} / 1048576
aiops_container_memory_working_set_bytes{job="docker-containers"} / 1048576
time() - aiops_container_sample_timestamp_seconds{job="docker-containers"}
aiops_container_collection_success{job="docker-containers"}
```

## Rollback to Stage 1 (not executed)

1. Remove only the appended docker-containers job block from the Prometheus config.
   Preserve all other jobs and settings; do not restore/reset the entire file.
2. Validate then hot-reload Prometheus:

```powershell
docker exec mca-major-project-1-prometheus-1 promtool check config /etc/prometheus/prometheus.yml
# Proceed only if validation succeeded.
Invoke-WebRequest -Method Post http://127.0.0.1:9090/-/reload -UseBasicParsing
```

3. Recreate only the collector from the two-file Stage 1 model, using the retained
   original image. This restores network_mode none and loopback-only serving:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml up -d --no-build --no-deps docker-stats-collector
```

No broker restart, database action, network deletion, volume deletion, file deletion,
prune or cAdvisor change is needed. Old Prometheus samples remain in its existing
volume until normal retention expires. Stage 2 source/docs may remain for review.

## Execution notes and command ledger

The first metric lint attempt piped through Windows PowerShell, which converted LF
to CRLF and caused promtool to reject gauge\\r. No reload occurred on that failure.
Repeating the pipeline entirely inside Linux passed. The first invocation of the
saved PowerShell verification script was blocked by execution policy; rerunning
with a process-only override passed. Neither failure required changes to collector
metrics, Docker security or system execution-policy settings.

Initial review commands and read-only Docker snapshots contained no environment
or credential output. Snapshot comparison used IDs/start times/mounts/networks.
All tests, configuration checks and builds ran sequentially. File edits used
apply_patch. Commands and outputs follow.

```powershell
docker compose version; Get-Content monitoring/docker-stats/transport.py, monitoring/docker-stats/Dockerfile, monitoring/docker-stats/test_stage1.py; docker exec mca-major-project-1-docker-stats-collector-1 wget -q -O - http://127.0.0.1:9108/metrics; docker network inspect mca-major-project-1_monitoring --format '{{range .Containers}}{{.Name}} {{end}}'; docker ps --format '{{.Names}} {{.Status}}'
```

```text
Review completed; Compose v2 support and live metrics inspected (see final results).
```

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml config --quiet; if ($LASTEXITCODE -ne 0) { throw 'Compose invalid' }; docker exec mca-major-project-1-prometheus-1 promtool check config /etc/prometheus/prometheus.yml
```

```text
Checking /etc/prometheus/prometheus.yml
 SUCCESS: /etc/prometheus/prometheus.yml is valid prometheus config file syntax
```

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml build docker-stats-collector
```

```text
Image aiops-docker-stats:1.1.0 Building 
#1 [internal] load local bake definitions
#1 reading from stdin 1.18kB done
#1 DONE 0.0s

#2 [internal] load build definition from Dockerfile
#2 transferring dockerfile: 310B 0.1s done
#2 DONE 0.1s

#3 [internal] load metadata for docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#3 DONE 0.1s

#4 [internal] load .dockerignore
#4 transferring context: 103B done
#4 DONE 0.0s

#5 [internal] load build context
#5 transferring context: 6.99kB 0.0s done
#5 DONE 0.0s

#6 [1/3] FROM docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#6 resolve docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6 0.0s done
#6 DONE 0.0s

#7 [2/3] WORKDIR /opt/stats
#7 CACHED

#8 [3/3] COPY transport.py broker.py collector.py probe.py ./
#8 DONE 0.2s

#9 exporting to image
#9 exporting layers
#9 exporting layers 0.2s done
#9 exporting manifest sha256:9e5728511a7b51a2fe8772b3ff6a5849e5d372718f57a19ca903abe1e5594623 0.0s done
#9 exporting config sha256:2edf7126364cbb2b262ea795de9d6c7bbe1ff1c8b15f90fffafedfb93efce784 0.0s done
#9 exporting attestation manifest sha256:3d713fb9e4da3d7decfd42a589eafba8170fc1cc2c2de0cf0c51bdee89277f0a
#9 exporting attestation manifest sha256:3d713fb9e4da3d7decfd42a589eafba8170fc1cc2c2de0cf0c51bdee89277f0a 0.0s done
#9 exporting manifest list sha256:ad8157da2277e4e0c4dcb50998c51a61896ac23ea5754eda1f89d328c4188a20 0.0s done
#9 naming to docker.io/library/aiops-docker-stats:1.1.0 done
#9 unpacking to docker.io/library/aiops-docker-stats:1.1.0 0.1s done
#9 DONE 0.6s

#10 resolving provenance for metadata file
#10 DONE 0.0s
 Image aiops-docker-stats:1.1.0 Built
```

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 48m --memory-swap 48m --cpus 0.5 --pids-limit 16 --tmpfs /tmp:rw,noexec,nosuid,size=4m --mount type=bind,source=C:/Users/Public/MCA-Major-Project-1/monitoring/docker-stats/test_stage1.py,target=/opt/stats/test_stage1.py,readonly --mount type=bind,source=C:/Users/Public/MCA-Major-Project-1/monitoring/docker-stats/test_stage2.py,target=/opt/stats/test_stage2.py,readonly aiops-docker-stats:1.1.0 python -B -m unittest -v test_stage1 test_stage2
```

```text
test_cpu_formula_and_reset (test_stage1.CollectorTests.test_cpu_formula_and_reset) ... ok
test_separate_series_and_no_stale_metrics_after_failure (test_stage1.CollectorTests.test_separate_series_and_no_stale_metrics_after_failure) ... ok
test_stopped_container_has_status_not_fake_usage (test_stage1.CollectorTests.test_stopped_container_has_status_not_fake_usage) ... ok
test_all_five_services_and_oneoff_exclusion (test_stage1.PolicyTests.test_all_five_services_and_oneoff_exclusion) ... ok
test_cache_bound_restart_and_stopped_container (test_stage1.PolicyTests.test_cache_bound_restart_and_stopped_container) ... ok
test_endpoint_allowlist_and_path_bypasses (test_stage1.PolicyTests.test_endpoint_allowlist_and_path_bypasses) ... ok
test_failed_refresh_clears_authorization (test_stage1.PolicyTests.test_failed_refresh_clears_authorization) ... ok
test_fixed_non_streaming_stats_and_sanitization (test_stage1.PolicyTests.test_fixed_non_streaming_stats_and_sanitization) ... ok
test_foreign_ids_denied (test_stage1.PolicyTests.test_foreign_ids_denied) ... ok
test_mutations_denied_without_engine_access (test_stage1.PolicyTests.test_mutations_denied_without_engine_access) ... ok
test_numeric_validation (test_stage1.PolicyTests.test_numeric_validation) ... ok
test_scope_and_sanitized_inventory (test_stage1.PolicyTests.test_scope_and_sanitized_inventory) ... ok
test_wire_level_restrictions (test_stage1.UnixHTTPTests.test_wire_level_restrictions) ... ok
test_explicit_network_opt_in (test_stage2.Stage2Tests.test_explicit_network_opt_in) ... ok
test_http_never_forwards_requests_and_stale_cache_fails (test_stage2.Stage2Tests.test_http_never_forwards_requests_and_stale_cache_fails) ... ok
test_metric_types_and_units (test_stage2.Stage2Tests.test_metric_types_and_units) ... ok

----------------------------------------------------------------------
Ran 16 tests in 1.101s

OK
```

```powershell
$one = docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --format json | ConvertFrom-Json; $two = docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml config --format json | ConvertFrom-Json; foreach ($name in @('postgres','backend','frontend','prometheus','grafana','docker-stats-broker')) { if (($one.services.$name | ConvertTo-Json -Depth 30 -Compress) -cne ($two.services.$name | ConvertTo-Json -Depth 30 -Compress)) { throw "Unexpected service change: $name" } }; foreach ($key in @('networks','volumes')) { if (($one.$key | ConvertTo-Json -Depth 15 -Compress) -cne ($two.$key | ConvertTo-Json -Depth 15 -Compress)) { throw "Unexpected $key change" } }; 'PASS: only collector service definition changed; network and volume definitions preserved'; docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml up -d --no-build --no-deps docker-stats-collector
```

```text
PASS: only collector service definition changed; network and volume definitions preserved
 Container mca-major-project-1-docker-stats-collector-1 Recreate 
 Container mca-major-project-1-docker-stats-collector-1 Recreated 
 Container mca-major-project-1-docker-stats-collector-1 Starting 
 Container mca-major-project-1-docker-stats-collector-1 Started
```

```powershell
docker exec mca-major-project-1-prometheus-1 wget -q -O - http://docker-stats-collector:9108/metrics | docker exec -i mca-major-project-1-prometheus-1 promtool check metrics; if ($LASTEXITCODE -ne 0) { throw 'Metric validation failed' }; (Invoke-WebRequest -Method Post 'http://127.0.0.1:9090/-/reload' -UseBasicParsing -TimeoutSec 10).StatusCode
```

```text
error while linting: text format parsing error in line 2: unknown metric type "gauge\r"
Metric validation failed
At line:2 char:203
+ ... ; if ($LASTEXITCODE -ne 0) { throw 'Metric validation failed' }; (Inv ...
+                                  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : OperationStopped: (Metric validation failed:String) [], RuntimeException
    + FullyQualifiedErrorId : Metric validation failed
```

```powershell
docker exec mca-major-project-1-prometheus-1 sh -c 'wget -q -O - http://docker-stats-collector:9108/metrics | promtool check metrics'; if ($LASTEXITCODE -ne 0) { throw 'Metric validation failed' }; (Invoke-WebRequest -Method Post 'http://127.0.0.1:9090/-/reload' -UseBasicParsing -TimeoutSec 10).StatusCode
```

```text
200
```

```powershell
& ./monitoring/docker-stats/verify_prometheus.ps1
```

```text
& : File C:\Users\Public\MCA-Major-Project-1\monitoring\docker-stats\verify_prometheus.ps1 cannot be loaded because 
running scripts is disabled on this system. For more information, see about_Execution_Policies at 
https:/go.microsoft.com/fwlink/?LinkID=135170.
At line:2 char:3
+ & ./monitoring/docker-stats/verify_prometheus.ps1
+   ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : SecurityError: (:) [], PSSecurityException
    + FullyQualifiedErrorId : UnauthorizedAccess
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File monitoring/docker-stats/verify_prometheus.ps1
```

```text
{
    "target":  "http://docker-stats-collector:9108/metrics",
    "health":  "up",
    "samplesAdvance":  true,
    "services":  [
                     {
                         "service":  "backend",
                         "id":  "6f678e5bb30ef9ab3fbd3423eb2cab830489bbd2ea489fd79bbac94f2e4d6626",
                         "collection_success":  1,
                         "working_set_bytes":  208441344,
                         "cpu_seconds":  123.9375,
                         "age_seconds":  14.169,
                         "cpu_cores_rate":  0.0129,
                         "cpu_percent":  2.3761,
                         "memory_bytes":  225820672
                     },
                     {
                         "service":  "frontend",
                         "id":  "9000cfdeefa149cff30af8d9c5e432c1137b2ad8840f7f5b2d6fb8d7bba7942c",
                         "collection_success":  1,
                         "working_set_bytes":  142004224,
                         "cpu_seconds":  32.2572,
                         "age_seconds":  14.2683,
                         "cpu_cores_rate":  0.0013,
                         "cpu_percent":  0.2775,
                         "memory_bytes":  162553856
                     },
                     {
                         "service":  "postgres",
                         "id":  "c046b3389569c5552cf29319d398af42527ff843a08a5c04d58c84f9d34e6bf3",
                         "collection_success":  1,
                         "working_set_bytes":  39464960,
                         "cpu_seconds":  46.0102,
                         "age_seconds":  13.9695,
                         "cpu_cores_rate":  0.007,
                         "cpu_percent":  2.1437,
                         "memory_bytes":  41705472
                     },
                     {
                         "service":  "prometheus",
                         "id":  "3b0c24c1b8b98be5f214f929fac9e85ba500c1dc50c7773c165a7e3ec49d0b02",
                         "collection_success":  1,
                         "working_set_bytes":  128802816,
                         "cpu_seconds":  33.7403,
                         "age_seconds":  14.0806,
                         "cpu_cores_rate":  0.0031,
                         "cpu_percent":  0.8414,
                         "memory_bytes":  189243392
                     },
                     {
                         "service":  "grafana",
                         "id":  "546eb3dfd785054a7f1dfc6eddf7eae6619f1ba2d74943df8bbd21cafe038b0c",
                         "collection_success":  1,
                         "working_set_bytes":  198254592,
                         "cpu_seconds":  74.2346,
                         "age_seconds":  14.0687,
                         "cpu_cores_rate":  0.0129,
                         "cpu_percent":  2.9358,
                         "memory_bytes":  245010432
                     }
                 ],
    "existingTargets":  [
                            {
                                "job":  "aiops-backend",
                                "health":  "up"
                            },
                            {
                                "job":  "docker-containers",
                                "health":  "up"
                            },
                            {
                                "job":  "prometheus",
                                "health":  "up"
                            },
                            {
                                "job":  "windows-exporter",
                                "health":  "down"
                            }
                        ]
}
```

```powershell
$foreignId = docker inspect aiops-cadvisor-test --format '{{.Id}}'; Get-Content -Raw monitoring/docker-stats/verify_live.py | docker exec -i mca-major-project-1-docker-stats-collector-1 python -B - $foreignId; if ($LASTEXITCODE -ne 0) { throw 'Live security check failed' }; foreach ($name in @('mca-major-project-1-docker-stats-broker-1','mca-major-project-1-docker-stats-collector-1')) { $c = docker inspect $name | ConvertFrom-Json; if ($c.HostConfig.Privileged -or !$c.HostConfig.ReadonlyRootfs -or $c.HostConfig.CapDrop -notcontains 'ALL' -or @($c.HostConfig.PortBindings.PSObject.Properties).Count -ne 0) { throw 'Security configuration changed' }; [pscustomobject]@{Name=$name;Health=$c.State.Health.Status;User=$c.Config.User;Network=$c.HostConfig.NetworkMode;Memory=$c.HostConfig.Memory;CPUs=$c.HostConfig.NanoCpus;Mounts=@($c.Mounts | Select-Object Destination,RW)} | ConvertTo-Json -Depth 4 -Compress }; docker exec mca-major-project-1-docker-stats-broker-1 cat /proc/net/tcp /proc/net/tcp6; docker stats --no-stream --format '{{.Name}} CPU={{.CPUPerc}} RAM={{.MemUsage}}' mca-major-project-1-docker-stats-broker-1 mca-major-project-1-docker-stats-collector-1; git diff -- monitoring/prometheus/prometheus.yml
```

```text
{
  "security_checks": "passed",
  "containers": [
    {
      "service": "frontend",
      "id": "9000cfdeefa1",
      "cpu_percent": 0.647,
      "ram_mib": 154.82,
      "working_set_mib": 134.94
    },
    {
      "service": "backend",
      "id": "6f678e5bb30e",
      "cpu_percent": 2.365,
      "ram_mib": 215.54,
      "working_set_mib": 198.45
    },
    {
      "service": "prometheus",
      "id": "3b0c24c1b8b9",
      "cpu_percent": 0.556,
      "ram_mib": 179.53,
      "working_set_mib": 121.73
    },
    {
      "service": "grafana",
      "id": "546eb3dfd785",
      "cpu_percent": 1.096,
      "ram_mib": 232.47,
      "working_set_mib": 187.41
    },
    {
      "service": "postgres",
      "id": "c046b3389569",
      "cpu_percent": 1.057,
      "ram_mib": 39.66,
      "working_set_mib": 37.29
    }
  ]
}
{"Name":"mca-major-project-1-docker-stats-broker-1","Health":"healthy","User":"0:10001","Network":"none","Memory":50331648,"CPUs":150000000,"Mounts":[{"Destination":"/run/broker","RW":true},{"Destination":"/var/run/docker.sock","RW":false}]}
{"Name":"mca-major-project-1-docker-stats-collector-1","Health":"healthy","User":"10001:10001","Network":"mca-major-project-1_monitoring","Memory":50331648,"CPUs":150000000,"Mounts":[{"Destination":"/run/broker","RW":false}]}
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode                                                     
  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
mca-major-project-1-docker-stats-broker-1 CPU=0.02% RAM=14.83MiB / 48MiB
mca-major-project-1-docker-stats-collector-1 CPU=0.02% RAM=11.65MiB / 48MiB
diff --git a/monitoring/prometheus/prometheus.yml b/monitoring/prometheus/prometheus.yml
index 572a710..ae73048 100644
--- a/monitoring/prometheus/prometheus.yml
+++ b/monitoring/prometheus/prometheus.yml
@@ -16,3 +16,11 @@ scrape_configs:
   - job_name: "windows-exporter"
     static_configs:
       - targets: ["host.docker.internal:9182"]
+
+  - job_name: "docker-containers"
+    scrape_interval: 15s
+    scrape_timeout: 5s
+    metrics_path: /metrics
+    sample_limit: 500
+    static_configs:
+      - targets: ["docker-stats-collector:9108"]
```

```powershell
$snapshot = foreach ($id in (docker ps -aq)) { $c = docker inspect $id | ConvertFrom-Json; [pscustomobject]@{Id=$c.Id; Name=$c.Name; StartedAt=$c.State.StartedAt; RestartCount=$c.RestartCount; Mounts=@($c.Mounts | Select-Object Name,Source,Destination,RW); Networks=@($c.NetworkSettings.Networks.PSObject.Properties.Name)} }; $snapshot | ConvertTo-Json -Depth 5 -Compress
```

```text
{"before":22,"after":22,"changed":["/mca-major-project-1-docker-stats-collector-1"]}
```

## References

Final repository/runtime check: `git diff --check` passed; `git diff --name-only`
lists only monitoring/prometheus/prometheus.yml (Stage 1 directory remains
untracked). `git status --short` shows that file and monitoring/docker-stats/.
`docker ps --filter label=com.docker.compose.project=mca-major-project-1 --format
'{{.Names}} {{.Status}}'` confirms broker, collector, PostgreSQL, backend,
Prometheus and Grafana healthy; frontend running. The separate
`docker ps --filter name=aiops-cadvisor-test --format '{{.Names}} {{.Status}}'`
check confirms cAdvisor remains healthy. These were read-only final checks.

- [Compose merge/reset behavior](https://docs.docker.com/reference/compose-file/merge/)
- [Prometheus scrape configuration and runtime reload](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)

Stop boundary: Prometheus integration complete. Backend and ML integration require
another explicit approval.


# Stage 1 validation record

Date: 2026-11-19. Scope: collector and Unix-socket broker only.

## Result

- Pre-deployment Linux suite: **13 tests passed**, 0 skipped, 0.523 seconds.
- Live checks: all five MCA services separately identified with CPU percentage,
  RAM usage, working set, effective limit and fresh timestamps.
- Live broker denied POST/DELETE, raw Docker routes, query-based streaming bypass
  and the existing cAdvisor ID. Collector has no Docker socket mount.
- Both services healthy; network mode none, no published ports, read-only rootfs,
  all capabilities dropped, no-new-privileges. Socket 0660, owner 0, group 10001.
- Broker /proc/net/tcp and tcp6 contained headers only (no TCP sockets).
- Limits verified: each 48 MiB memory+swap, 0.15 CPU and 16 PIDs.
- Settled resource snapshot: broker 12.65 MiB / 0.12% CPU / 1 PID;
  collector 10.99 MiB / 0.10% CPU / 2 PIDs. Combined 23.64 MiB.
  Earlier probe-time snapshot: broker 11.70 MiB, collector 19.09 MiB;
  collector CPU briefly 15.44% while a health/probe process was active. These are
  snapshots, not long-term capacity guarantees.
- Built image: 68,895,369 bytes (Docker-reported size), ID
  sha256:9daedf35e97b8d227468721e5badd55e6f1ad748ca663f5932e7a3053fe79245.
- All 20 pre-existing containers unchanged in ID, start time, state, restart count,
  mounts and network attachments. Exactly two new Stage 1 containers added.
- Existing service/network/volume definitions compared between base and merged
  Compose configuration: equal. A single new socket volume was added.
- Backend healthy/database connected, frontend HTTP 200; four existing services
  healthy, frontend running. cAdvisor remains healthy and untouched.
- Prometheus remains backend UP, self UP, Windows exporter DOWN. No Stage 2 scrape
  or integration was configured.
- Existing tracked files have zero diff. No Git credential, commit or push action.

## Files added (no existing file modified)

| File | Purpose |
|---|---|
| [broker.py](./broker.py) | Strict endpoint/method/scope policy, sanitization, Unix server |
| [transport.py](./transport.py) | Bounded Unix HTTP client |
| [collector.py](./collector.py) | Sequential snapshots and loopback metric exposition |
| [probe.py](./probe.py) | Container health probes |
| [Dockerfile](./Dockerfile) | Digest-pinned minimal stdlib-only image |
| [.dockerignore](./.dockerignore) | Four source files only in build context |
| [compose.stage1.yml](./compose.stage1.yml) | Optional two-service override and new socket volume |
| [test_stage1.py](./test_stage1.py) | Isolated policy, HTTP and collector tests |
| [verify_live.py](./verify_live.py) | Read-only real runtime validation |
| [README.md](./README.md) | Design, restrictions, commands, metrics, rollback |
| [VALIDATION.md](./VALIDATION.md) | This command/result record |

## Limits and deferred checks

No production container was stopped/restarted for testing; stopped/replacement and
counter-reset behavior was exercised with controlled fixtures. Existing backend,
frontend and ML suites were not rerun because none of their code or configuration
changed. No schema migration or database write was performed by this work; database
content was not exported or checksummed. No soak/load test or image CVE scan was
performed. Broker code execution would still compromise its highly privileged
Docker-socket access: method restrictions are enforced in broker code, not by the
read-only socket mount. See README for the explicit trust boundary.

Rollback: stop only docker-stats-collector and docker-stats-broker using the scoped
command in [README](./README.md#rollback), retaining all volumes/files. No existing
service restoration is needed. Prometheus/backend integration requires Stage 2
approval.

## Initial inspection and tooling

Executed sequentially before implementation:

```powershell
git status --short
Get-Content docker-compose.yml
Get-Content backend/requirements.txt
Get-Content 'C:/Users/kr575/AppData/Roaming/Code/agentPlugins/vscode-synced-customization-agent-host-codex-1621225805/809867441/skills/python-fact-grounded-coding/SKILL.md'
docker image ls --format '{{.Repository}}:{{.Tag}} {{.Size}}'
Get-ChildItem .venv/Scripts/python.exe
docker manifest inspect python:3.13.9-alpine3.22
& 'C:/Users/Public/MCA-Major-Project-1/.venv/Scripts/python.exe' -B -m unittest discover -s monitoring/docker-stats -p test_stage1.py -v
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --quiet
```

Initial working tree clean. Image manifest lookup succeeded; selected amd64 digest
is pinned in Dockerfile. Initial Windows unittest exited 1 before running tests:
Python on Windows lacks socketserver.UnixStreamServer. No TCP fallback was added;
all subsequent tests used the actual Linux runtime with no daemon socket. Compose
validation passed. The Python configuration tools selected the existing workspace
interpreter (reported Python 3.15.2); no dependencies were installed. Editor
problems check returned no errors. Official Docker Engine API/runtime documentation
was consulted (links in README).

## Build, deployment and verification command ledger

Commands below are in execution order; no tests/builds ran concurrently.
The build and startup were polled until exit 0. The temporary validation container
used --rm and had neither Docker access nor networking. No pre-existing container
was removed. File creation used apply_patch; no shell deletion commands were used.

### 1

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml build docker-stats-broker
```

```text
Image aiops-docker-stats:1.0.0 Building 
#1 [internal] load local bake definitions
#1 reading from stdin 642B done
#1 DONE 0.0s

#2 [internal] load build definition from Dockerfile
#2 transferring dockerfile:
#2 transferring dockerfile: 310B 0.1s done
#2 DONE 0.2s

#3 [internal] load metadata for docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#3 ...

#4 [auth] library/python:pull token for registry-1.docker.io
#4 DONE 0.0s

#3 [internal] load metadata for docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#3 DONE 3.0s

#5 [internal] load .dockerignore
#5 transferring context: 103B done
#5 DONE 0.1s

#6 [internal] load build context
#6 DONE 0.0s

#7 [1/3] FROM docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#7 resolve docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#7 resolve docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6 0.0s done
#7 DONE 0.2s

#6 [internal] load build context
#6 transferring context: 12.83kB 0.0s done
#6 DONE 0.1s

#7 [1/3] FROM docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#7 sha256:d24e45344b415b3025bddd3c7795b3b3f9883beea1dc700ee52587c432184eba 0B / 456.92kB 0.2s
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 0B / 12.38MB 0.2s
#7 sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b 0B / 3.80MB 0.2s
#7 sha256:6f6fa290b4c73bf1d47f30315e9949e2fbfc992ad584f6318856c72555b253db 0B / 248B 0.2s
#7 sha256:d24e45344b415b3025bddd3c7795b3b3f9883beea1dc700ee52587c432184eba 456.92kB / 456.92kB 0.6s
#7 sha256:d24e45344b415b3025bddd3c7795b3b3f9883beea1dc700ee52587c432184eba 456.92kB / 456.92kB 0.6s done
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 2.10MB / 12.38MB 0.9s
#7 sha256:6f6fa290b4c73bf1d47f30315e9949e2fbfc992ad584f6318856c72555b253db 248B / 248B 1.0s done
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 5.24MB / 12.38MB 1.2s
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 6.29MB / 12.38MB 1.4s
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 7.34MB / 12.38MB 1.5s
#7 sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b 1.05MB / 3.80MB 1.4s
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 8.39MB / 12.38MB 1.7s
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 9.44MB / 12.38MB 1.8s
#7 sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b 2.10MB / 3.80MB 1.7s
#7 sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b 3.80MB / 3.80MB 1.9s done
#7 extracting sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b
#7 sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780 12.38MB / 12.38MB 2.1s done
#7 extracting sha256:2d35ebdb57d9971fea0cac1582aa78935adf8058b2cc32db163c98822e5dfa1b 0.7s done
#7 DONE 2.8s

#7 [1/3] FROM docker.io/library/python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
#7 extracting sha256:d24e45344b415b3025bddd3c7795b3b3f9883beea1dc700ee52587c432184eba
#7 extracting sha256:d24e45344b415b3025bddd3c7795b3b3f9883beea1dc700ee52587c432184eba 0.5s done
#7 extracting sha256:0c1a564c7d4a34452712d895e8047635d9a6ba701e9f526f403907ed67d7c780
```

Command continued asynchronously and completed with exit 0.

### 2

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 48m --memory-swap 48m --cpus 0.5 --pids-limit 16 --tmpfs /tmp:rw,noexec,nosuid,size=4m --mount type=bind,source=C:/Users/Public/MCA-Major-Project-1/monitoring/docker-stats/test_stage1.py,target=/opt/stats/test_stage1.py,readonly aiops-docker-stats:1.0.0 python -B -m unittest -v test_stage1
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

----------------------------------------------------------------------
Ran 13 tests in 0.523s

OK
```

### 3

```powershell
$ids = docker ps -aq; $snapshot = foreach ($id in $ids) { $c = docker inspect $id | ConvertFrom-Json; [pscustomobject]@{Id=$c.Id; Name=$c.Name; StartedAt=$c.State.StartedAt; Status=$c.State.Status; RestartCount=$c.RestartCount; Mounts=@($c.Mounts | Select-Object Name,Source,Destination,RW); Networks=@($c.NetworkSettings.Networks.PSObject.Properties.Name)} }; $snapshot | ConvertTo-Json -Depth 5 -Compress
```

```text
Sanitized container baseline captured (IDs, start times, states, mounts, networks).
```

### 4

```powershell
$base = docker compose -f docker-compose.yml config --format json | ConvertFrom-Json; $stage = docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --format json | ConvertFrom-Json; foreach ($name in @('postgres','backend','frontend','prometheus','grafana')) { if (($base.services.$name | ConvertTo-Json -Depth 30 -Compress) -cne ($stage.services.$name | ConvertTo-Json -Depth 30 -Compress)) { throw "Existing service changed: $name" } }; if (($base.networks | ConvertTo-Json -Depth 10 -Compress) -cne ($stage.networks | ConvertTo-Json -Depth 10 -Compress)) { throw 'Networks changed' }; foreach ($v in @('postgres_data','prometheus_data','grafana_data')) { if (($base.volumes.$v | ConvertTo-Json -Compress) -cne ($stage.volumes.$v | ConvertTo-Json -Compress)) { throw 'Existing volume changed' } }; 'PASS: five existing service definitions, networks and existing volumes unchanged'; docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --quiet
```

```text
PASS: five existing service definitions, networks and existing volumes unchanged
```

### 5

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml up -d --no-build --no-deps docker-stats-broker docker-stats-collector
```

```text
Volume mca-major-project-1_docker_stats_socket Creating 
 Volume mca-major-project-1_docker_stats_socket Creating 
 Volume mca-major-project-1_docker_stats_socket Created 
 Volume mca-major-project-1_docker_stats_socket Created 
 Container mca-major-project-1-docker-stats-broker-1 Creating 
 Container mca-major-project-1-docker-stats-broker-1 Created 
 Container mca-major-project-1-docker-stats-collector-1 Creating 
 Container mca-major-project-1-docker-stats-collector-1 Created 
 Container mca-major-project-1-docker-stats-broker-1 Starting 
 Container mca-major-project-1-docker-stats-broker-1 Started 
 Container mca-major-project-1-docker-stats-broker-1 Waiting
```

Command continued asynchronously and completed with exit 0.

### 6

```powershell
$foreignId = docker inspect aiops-cadvisor-test --format '{{.Id}}'; Get-Content -Raw monitoring/docker-stats/verify_live.py | docker exec -i mca-major-project-1-docker-stats-collector-1 python -B - $foreignId
```

```text
{
  "security_checks": "passed",
  "containers": [
    {
      "service": "frontend",
      "id": "9000cfdeefa1",
      "cpu_percent": 0.351,
      "ram_mib": 164.16,
      "working_set_mib": 138.93
    },
    {
      "service": "backend",
      "id": "6f678e5bb30e",
      "cpu_percent": 2.222,
      "ram_mib": 223.66,
      "working_set_mib": 207.41
    },
    {
      "service": "prometheus",
      "id": "3b0c24c1b8b9",
      "cpu_percent": 0.67,
      "ram_mib": 69.95,
      "working_set_mib": 61.73
    },
    {
      "service": "grafana",
      "id": "546eb3dfd785",
      "cpu_percent": 1.696,
      "ram_mib": 233.7,
      "working_set_mib": 192.14
    },
    {
      "service": "postgres",
      "id": "c046b3389569",
      "cpu_percent": 1.048,
      "ram_mib": 41.65,
      "working_set_mib": 39.33
    }
  ]
}
```

### 7

```powershell
$names = @('mca-major-project-1-docker-stats-broker-1','mca-major-project-1-docker-stats-collector-1'); foreach ($name in $names) { $c = docker inspect $name | ConvertFrom-Json; if ($c.HostConfig.Privileged -or !$c.HostConfig.ReadonlyRootfs -or $c.HostConfig.NetworkMode -ne 'none' -or $c.HostConfig.Memory -ne 50331648 -or $c.HostConfig.MemorySwap -ne 50331648 -or $c.HostConfig.NanoCpus -ne 150000000 -or $c.HostConfig.PidsLimit -ne 16 -or $c.HostConfig.CapDrop -notcontains 'ALL' -or $c.HostConfig.SecurityOpt -notcontains 'no-new-privileges:true' -or @($c.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) { throw "Runtime constraints failed: $name" }; [pscustomobject]@{Name=$name; Health=$c.State.Health.Status; User=$c.Config.User; Network=$c.HostConfig.NetworkMode; MemoryMiB=$c.HostConfig.Memory/1MB; CPUs=$c.HostConfig.NanoCpus/1e9; Privileged=$c.HostConfig.Privileged; ReadonlyRootfs=$c.HostConfig.ReadonlyRootfs; Mounts=@($c.Mounts | Select-Object Destination,RW)} | ConvertTo-Json -Depth 4 -Compress }; docker stats --no-stream --format '{{.Name}} CPU={{.CPUPerc}} RAM={{.MemUsage}} PIDs={{.PIDs}}' mca-major-project-1-docker-stats-broker-1 mca-major-project-1-docker-stats-collector-1; docker exec mca-major-project-1-docker-stats-broker-1 sh -c 'stat -c "%a %u %g" /run/broker/stats.sock; cat /proc/net/tcp; cat /proc/net/tcp6'; docker image inspect aiops-docker-stats:1.0.0 --format '{{.Id}} size={{.Size}}'
```

```text
{"Name":"mca-major-project-1-docker-stats-broker-1","Health":"healthy","User":"0:10001","Network":"none","MemoryMiB":48,"CPUs":0.15,"Privileged":false,"ReadonlyRootfs":true,"Mounts":[{"Destination":"/run/broker","RW":true},{"Destination":"/var/run/docker.sock","RW":false}]}
{"Name":"mca-major-project-1-docker-stats-collector-1","Health":"healthy","User":"10001:10001","Network":"none","MemoryMiB":48,"CPUs":0.15,"Privileged":false,"ReadonlyRootfs":true,"Mounts":[{"Destination":"/run/broker","RW":false}]}
mca-major-project-1-docker-stats-broker-1 CPU=0.02% RAM=11.7MiB / 48MiB PIDs=1
mca-major-project-1-docker-stats-collector-1 CPU=15.44% RAM=19.09MiB / 48MiB PIDs=3
BusyBox v1.37.0 (2025-08-05 16:40:33 UTC) multi-call binary.

Usage: stat [-ltf] [-c FMT] FILE...

Display file (default) or filesystem status

	-c FMT	Use the specified format
	-f	Display filesystem status
	-L	Follow links
	-t	Terse display

FMT sequences for files:
 %a	Access rights in octal
 %A	Access rights in human readable form
 %b	Number of blocks allocated (see %B)
 %B	Size in bytes of each block reported by %b
 %d	Device number in decimal
 %D	Device number in hex
 %f	Raw mode in hex
 %F	File type
 %g	Group ID
 %G	Group name
 %h	Number of hard links
 %i	Inode number
 %n	File name
 %N	File name, with -> TARGET if symlink
 %o	I/O block size
 %s	Total size in bytes
 %t	Major device type in hex
 %T	Minor device type in hex
 %u	User ID
 %U	User name
 %x	Time of last access
 %X	Time of last access as seconds since Epoch
 %y	Time of last modification
 %Y	Time of last modification as seconds since Epoch
 %z	Time of last change
 %Z	Time of last change as seconds since Epoch

FMT sequences for file systems:
 %a	Free blocks available to non-superuser
 %b	Total data blocks
 %c	Total file nodes
 %d	Free file nodes
 %f	Free blocks
 %i	File System ID in hex
 %l	Maximum length of filenames
 %n	File name
 %s	Block size (for faster transfer)
 %S	Fundamental block size (for block counts)
 %t	Type in hex
 %T	Type in human readable form
sha256:9daedf35e97b8d227468721e5badd55e6f1ad748ca663f5932e7a3053fe79245 size=68895369
```

### 8

```powershell
$ids = docker ps -aq; $snapshot = foreach ($id in $ids) { $c = docker inspect $id | ConvertFrom-Json; [pscustomobject]@{Id=$c.Id; Name=$c.Name; StartedAt=$c.State.StartedAt; Status=$c.State.Status; RestartCount=$c.RestartCount; Mounts=@($c.Mounts | Select-Object Name,Source,Destination,RW); Networks=@($c.NetworkSettings.Networks.PSObject.Properties.Name)} }; $snapshot | ConvertTo-Json -Depth 5 -Compress
```

```json
{
  "exit_code": 0,
  "baselineContainers": 20,
  "unchanged": 20,
  "changed": [],
  "newContainers": [
    "/mca-major-project-1-docker-stats-collector-1",
    "/mca-major-project-1-docker-stats-broker-1"
  ]
}
```

### 9

```powershell
docker exec mca-major-project-1-docker-stats-broker-1 stat -c %a:%u:%g /run/broker/stats.sock; docker exec mca-major-project-1-docker-stats-broker-1 cat /proc/net/tcp /proc/net/tcp6; docker stats --no-stream --format '{{.Name}} CPU={{.CPUPerc}} RAM={{.MemUsage}} PIDs={{.PIDs}}' mca-major-project-1-docker-stats-broker-1 mca-major-project-1-docker-stats-collector-1; docker ps --filter label=com.docker.compose.project=mca-major-project-1 --format '{{.Names}} {{.Status}}'; docker ps --filter name=aiops-cadvisor-test --format '{{.Names}} {{.Status}}'; (Invoke-RestMethod 'http://127.0.0.1:8000/api/health') | ConvertTo-Json -Compress; (Invoke-WebRequest 'http://127.0.0.1:5173' -UseBasicParsing).StatusCode; (Invoke-RestMethod 'http://127.0.0.1:9090/api/v1/targets').data.activeTargets | Select-Object @{n='job';e={$_.labels.job}},health; git diff --exit-code; git status --short
```

```text
660:0:10001
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode                                                     
  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
mca-major-project-1-docker-stats-broker-1 CPU=0.12% RAM=12.65MiB / 48MiB PIDs=1
mca-major-project-1-docker-stats-collector-1 CPU=0.10% RAM=10.99MiB / 48MiB PIDs=2
mca-major-project-1-docker-stats-collector-1 Up 3 minutes (healthy)
mca-major-project-1-docker-stats-broker-1 Up 3 minutes (healthy)
mca-major-project-1-frontend-1 Up 50 minutes
mca-major-project-1-backend-1 Up 50 minutes (healthy)
mca-major-project-1-prometheus-1 Up 50 minutes (healthy)
mca-major-project-1-grafana-1 Up 50 minutes (healthy)
mca-major-project-1-postgres-1 Up 50 minutes (healthy)
aiops-cadvisor-test Up 31 minutes (healthy)
{"status":"ok","database":"connected"}
200

?? monitoring/docker-stats/
job              health
---              ------
aiops-backend    up    
prometheus       up    
windows-exporter down
```

## Inspection correction

The combined runtime inspection attempted a shell-wrapped BusyBox stat command;
Windows quoting caused stat to print usage, and that subcommand did not verify
socket mode or TCP state. The subsequent direct docker exec stat and cat commands
succeeded: 660:0:10001 and empty TCP tables. This failure is retained in the ledger.

## Final repository checks

Executed after writing this report:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Compose configuration failed' }
git diff --check
if ($LASTEXITCODE -ne 0) { throw 'Whitespace check failed' }
git diff --exit-code
if ($LASTEXITCODE -ne 0) { throw 'Existing tracked files changed' }
git status --short
Get-ChildItem monitoring/docker-stats -File | Select-Object -ExpandProperty Name
```

Exit 0: valid Compose configuration, no tracked-file diff or whitespace errors;
Git status contains only the new monitoring/docker-stats directory. All eleven
files listed above exist. The editor problems check returned no errors. Git diff
checks do not inspect untracked file contents; source behavior was verified by the
Linux tests and live probes. This final results paragraph is documentation only;
no build is needed because documentation/tests are excluded from the image context.


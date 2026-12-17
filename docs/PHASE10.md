# Phase 10 intelligent monitoring

Branch base `a807546`. See live checkpoint below. No schema change. Existing manual detection and predictive controls remain independent.

## Opt-in requirements

GCP Compose maps these settings into the backend without the GCP_ prefix.

|Variable|Default|Meaning|
|---|---|---|
|GCP_ML_MONITOR_ENABLED|false|Start only with the existing global HTTP detector enabled|
|GCP_ML_MONITOR_RESOURCE_ID|empty|One registered MiniShop UUID, bound to a full runtime ID|
|GCP_ML_MONITOR_INTERVAL_SECONDS|300|Minimum interval after completion, 60–3600 seconds|
|GCP_ML_MONITOR_COOLDOWN_SECONDS|900|Minimum wait after new anomalies, 60–86400 seconds|
|GCP_ML_MONITOR_MEMORY_MIB|512|Admission ceiling for current cgroup usage plus 96 MiB reserve|

The candidate includes the Phase 8B optional AQ. prefix parser in Settings and the 15-second timeout in compose.gcp-gemini.yml. Omit phase8b/compat.yml for this candidate because its old class hides the ML settings. Keep provider.env and the external key file. Reserve the old override for rollback. Never repoint a binding automatically.

The active owner must be an admin or DevOps engineer. An explicit Intelligent AIOps mode with the matching HTTP preference revision is required. Manual mode, restore, conflicts and missing bindings suppress inference writes. The UI's HTTP heartbeat does not establish ML health. Check `ml_monitor_success` and `ml_monitor_failure` audit actions for the selected UUID. Mode changes retain the existing mode audit. SQL failures can prevent audit persistence and are logged generically.

A single thread polls every 15 seconds. A PostgreSQL transaction advisory lock excludes overlapping automatic ML cycles across replicas. Existing resource row locks serialize persistence with manual replay. Inference uses up to 60 minutes of CPU cores and working-set bytes, capped at 240 rows with one model job. The first cycle considers the full window. Later cycles persist only timestamps beyond the last successful watermark. A cooldown longer than the lookback can leave observation gaps. Isolation Forest contamination can label relative outliers under healthy load.

Memory admission fails closed without a finite cgroup v2 limit. The container enforces the hard cap. The admission guard does not reserve memory or constrain manual requests.

## Focused validation

2026-12-16 GCP result for the change-only overlay on the existing release source: **13 passed in 37.428 seconds**. Seven existing PostgreSQL checks covered locking, rollback, stale data, integrity constraints and concurrent duplicate/escalation writes. Six Phase 10 checks covered the scheduler, competing workers, mode transitions and cooldown, failure guards, four concurrent identical ML writes, forecast lifecycle and memory. Replaying the same scored window produced one incident and one set of anomalies.

Synthetic CPU and memory series went through the real forecast engine and PostgreSQL. Forecast peaks of 50, 80, 85, 90, 95, 40 and 85 percent yielded cumulative alert counts of 0, 2, 2, 4, 4, 4 and 6. Both episode IDs cleared on recovery and changed on recurrence. No live workload or predictive alert was generated.

120 accelerated inference/persistence cycles with 240 observations each recorded a maximum sampled process RSS of 200.1 MiB, 0.1 MiB growth between warm and final ten-cycle means, and 147.6 MiB cgroup peak under a 512 MiB cap. Process RSS includes shared mappings and differs from cgroup accounting. This is not a wall-clock soak or proof of combined production capacity. Browser behavior, Compose activation, real telemetry and the VM Gemini overlay remain untested in Phase 10.

Use a private, disposable Linux directory under /tmp/phase10-<unique> containing backend/app and tests/predictive_isolated. Run `bash tests/predictive_isolated/run_phase10.sh` only in that isolated copy. Requires cached validation-74cced5 backend and PostgreSQL 17.5 images. The harness creates an internal network, tmpfs database, read-only code mounts and capped test clients. No production credentials, volumes, Prometheus calls, or published ports. The profile accelerates scheduling with a synthetic clock.

## Candidate evidence and release plan

2026-12-16 GCP preparation. Both local candidate images inherit the exact cached Phase 9 parents listed in [the baseline manifest](FINAL_VALIDATION_REPORT.md). The tag suffix identifies the staged application tree before docs and tests. Verify full IDs before use.

|Image|Docker SHA-256|
|---|---|
|aiops-phase10-backend:09449d2174ff|96a966dff8c2d79cfdab8cc1c41c527a3ce6e6e7517f0ea0e686b48b3d620242|
|aiops-phase10-frontend:09449d2174ff|eb4c2b2c462633d449f9b7a77453a60e5cb6ae102a415008fd5734a77c18a7da|

The seven staged application and Compose file hashes matched the VM preparation files. For offline reconstruction, export `git diff a807546 HEAD -- backend/app frontend/src/components/DemonstrationMode.tsx compose.gcp.yml compose.gcp-gemini.yml` as candidate.patch. Copy only that patch and the files in deployment/gcp/phase10 to a new private /tmp/phase10-prep-* directory on the validation VM. prepare.sh refuses existing tags. check.sh uses temporary settings and a private network. Keep the existing verified images unless rebuilding is necessary.

The resolved 11-service configuration passed with ML off and unbound. The old backend migrated disposable PostgreSQL and the candidate reported 20261206_0008 at head. No schema change or downgrade required. The isolated candidate explicitly enabled ML for one synthetic resource. FastAPI startup ran all three workers together. All recorded success, database health passed and the mode API returned active. Gemini SDK transport was mocked with generated credentials. The real read-only broker policy ran with synthetic inventory and in-process transport. Actual restart remained disabled. An ML event was written, directly submitted to disposable Loki and read through LokiReader. Eight frontend mode tests passed in the candidate image. These checks excluded external provider access, live telemetry, real broker sockets, Alloy forwarding and browser end-to-end testing.

**Budget.** The VM reported two CPUs, 7,934 MiB RAM, 6,477 MiB available, no swap and 33 GiB disk free during validation. Combined service caps total 4,064 MiB and 5.45 CPUs. CPU caps exceed available cores and do not guarantee throughput. Backend retains 1,536 MiB and 1.5 CPU, frontend 512 MiB and 0.5 CPU. The isolated backend peaked at 188.4 MiB under a 512 MiB cap. Keep one backend, single-thread model fitting and ML off for the initial rollout. Recheck available memory, CPU contention, log quota headroom and worker freshness before activation.

### Historical rollout plan

1. Preserve the original release tree, phase8e-final/stack.sh, external files, mounted parser, image IDs, current bindings and a verified database backup. Check actual identities and revision against the baseline. Stop on drift.
2. Stage a separate wrapper retaining the stable project name, project directory and four protected environment files. Use the file order in check.sh with the candidate base and Gemini YAML, retaining Phase 7E, 7F and 8E overlays. Append images.yml last and omit compat.yml. Use real operator-managed bindings only after approval. Never run the synthetic check configuration as a deployment. Review the resolved differences privately. Require ML false, empty ML UUID, faults disabled, unchanged MiniShop identity and no unexpected dependency changes.
3. Within the approved window drain access. Replace only backend then frontend with no builds, pulls or dependency recreation. Rotate the backend log stream before replacement and register the new backend runtime. Update the external log resource mapping and verify both sources. Preserve historical registrations. Check five targets, API health, frontend, worker cycles, provider configuration, read-only broker pins and audit history before reopening. ML enablement requires a separate decision and the current MiniShop UUID.
4. On failed gates or resource pressure stop the rollout. Restore the stable wrapper, Phase 8B mount, timeout and prior image IDs. Replace only affected services. A recreated backend requires another new stream and resource binding even on rollback. Keep ML off, preserve volumes and history, repeat all gates. No blanket stack recreation or database downgrade. This rollback procedure has not been executed.

## Live checkpoint for c153594

2026-12-16 UTC. Archived handover and live validation recorded a healthy UI and API, anonymous access denied, successful Gemini response without fallback and both log sources available. Predictive telemetry recovered on the subsequent scheduled evaluation. The initial rollout retained manual HTTP pause and ML off.

The later supervised run completed 30 minutes at 19:12 UTC. At the last sample ML was enabled, Intelligent AIOps HTTP active, demo disabled and broker healthy. Backend used 167.6 MiB and frontend 127.8 MiB with zero restarts and no OOM flags for either. These are historical readings only.
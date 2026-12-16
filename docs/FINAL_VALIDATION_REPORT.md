# Phase 9 final validation and handover

**PASS for the running deployment and read-only handover.** Sampled 2026-12-16 17:26–17:31 UTC on aiops-server-01 via IAP. Release root `~/projects/aiops-validation-74cced5`. Used `phase8e-final/stack.sh`, filtered inspection, GET requests, deployed code inspection and PostgreSQL read-only transactions. No rebuild, lifecycle operation, fault, provider call or regression suite. See [operations](DEPLOYMENT_RUNBOOK.md), [limits](PROJECT_LIMITATIONS.md) and [demo and screenshot checklist](DEMONSTRATION_GUIDE.md).

## Architecture and live evidence

- Loopback frontend 5173 → backend 8000 → PostgreSQL. MiniShop is on loopback 8011. No other host ports published by the stack. UI returned 200, API health returned ok and database connected. Alembic version `20261206_0008` matches the remediation migration.
- Node exporter, reduced stats broker → collector, backend and MiniShop feed Prometheus. All five jobs up with empty errors including Prometheus self-monitoring. Scrapes occurred at 17:28:17–27. MiniShop HTTP sample age 7.1 seconds.
- Backend workers on the final MiniShop registration recorded 24,305 HTTP successes through 17:30:07 and 1,254 predictive successes through 17:26:34. CPU and memory normal at the latter evaluation, within the 300-second cycle at sampling. No failure actions on that registration. Across history the last HTTP failure was December 12 and predictive failure December 6. Zero predictive alerts stored.
- Backend and MiniShop files → Alloy → Loki → enabled backend search. Loki ready and both labels present within 100 seconds. Dedicated loop filesystems under `/var/lib/aiopslogs` reported backend 24% of 26 MiB, MiniShop 21% of 26, Alloy 1% of 104 and Loki 1% of 2,951 usable filesystem MiB (rounded). Space timer active. Docker json-file rotation limited to two files each, three services at 1m and eight at 5m. Root 32% used.
- MiniShop resource `333c5f02-6481-4b73-bcd8-f9c023ba2c26` maps to runtime `35958586d5a8…`. Prediction, HTTP telemetry, remediation and log binding agree. Backend log resource `1e9db932-7089-4e27-87f7-320ccb02537b` maps to `796e23f3ee6c…`. Full container and image inventory matched `phase8e-final/deployed`.
- Private remediation broker returned 401 without credentials and 200 for authenticated pinned health. Read-only enabled, global emergency disable false, project disabled false at version 6, zero active execution guards. Deployed executor unconditionally raises `actual_restart_disabled` on restart. Backend demo off and emergency-disabled. MiniShop demo, socket and checkout flags false, no demo socket mount. Active role DEVOPS_ENGINEER.
- Gemini selected, model `gemini-3.1-flash-lite`, file credential loaded. Phase 8B recorded provider success and separate throttled fallback. Phase 8E HTTP incident returned deterministic `no_evidence` before provider invocation. No live inference claim.

## History and lifecycle

38,406 audit rows at sampling dating to November 30, 11 infrastructure registrations, 17 anomalies since December 3, one knowledge article and four incidents. The December 3 incident remains resolved and two December 6 incidents remain open. The December 12 incident `bfedadfc-8e11-42f5-bac3-a0b32ec9d0dc` belongs to the earlier registration `ab8756f7…`. Detected 07:46:31.676, acknowledged 07:52:59.478 and resolved 07:52:59.498 UTC. Two approval events and two successful linked executions survive, health_check in dry_run and resource_diagnostics in read_only. These observations establish historical continuity without asserting a complete backup comparison.

## Source and deployed image manifest

Validation release `74cced57019f661a3da34878fdc77410700e02eb` per release directory, image tags and build manifest. Local deployment/gcp-linux HEAD `433842ca9a9995f93e049b3cca882714700b6534` changes only minishop/tests/test_shop.py since that revision. No tracked edits at entry. HEAD is not the image tag. Image IDs below are Docker SHA-256 values. H means healthy and R means running without a Docker health check. All 11 running with zero restarts and no OOM flag. CPU and memory are one sample.

|Service|State|CPU %|MiB used / limit|Image ID|
|---|---|---:|---:|---|
|backend|H|3.38|191.1 / 1536|9bf5766ba37e744804c548b07c018bd9ba5cf87c489774a312cb22f580ebf619|
|frontend|R|0.07|107.1 / 512|4411467de059c264b01ebfb76e8d52d6087205790b195ec5c45f79e70ac93e17|
|minishop|H|0.23|32.43 / 256|bfd5577ad5927eb54b707254209512edff38481b1456ef75f3a264013498e1f1|
|docker-stats-broker|H|7.02|15.11 / 48|b9f46d18395b327cab02c3d3b3b7a0b3b524938a983bde81f72c5b2a589090df|
|docker-stats-collector|H|0.03|11.65 / 48|b9f46d18395b327cab02c3d3b3b7a0b3b524938a983bde81f72c5b2a589090df|
|remediation-broker|R|0.02|11.42 / 64|b5bfbb555f9966fe0a1b6d7ac4fc6287bb0ac19ff94ffef2fb36a2b518a19052|
|postgres 17.5-alpine3.21|H|11.85|62.74 / 512|5d004e058f520673f1f6edbad6b1603d5dab4c818e257c041889ef64672a8cc4|
|prometheus v3.5.0|H|0.03|44.51 / 512|63805ebb8d2b3920190daf1cb14a60871b16fd38bed42b857a3182bc621f4996|
|node-exporter v1.9.1|R|0|11.86 / 64|d00a542e409ee618a4edc67da14dd48c5da66726bbd5537ab2af9c1dfc442c8a|
|alloy|R|0.59|46.33 / 128|74a1164f67d9ca7aa08e2d83cbe757bfcc1347376f89b90ac41ab1b668881ee9|
|loki|R|0.91|60.75 / 384|4c86f2ad5003304c8da84d29da2279b04eb999d716f8089c88e4fa4a44b0781e|

## Deployment corrections at verification time

All four untracked files under `deployment/gcp/phase7f/` matched VM copies by SHA-256. Only broker.yml (0.35 CPU) is selected by the final wrapper. rollback.yml clears optional UUIDs and disables features, retry.sh gates on health and probe-test.sh is a test helper. No replay or rollback validation here.

Preserve phase7e/compose.candidate.yml, phase8b/compat.yml (15-second timeout and read-only config mount), phase8e-final/{monitor,nocopy,broker}.yml and stack.sh. The deployed `/opt/aiops-phase8b/config.py` matches phase8b/config.py at SHA-256 `18d5d58efa63ba99e38804b0a495d41db9787c2c7c95fe3bb009e91c7cb34539`. It accepts the optional AQ. key prefix. This override is outside the backend image. Keep environment, credentials and bindings private.

## Evidence index relative to release root

|Evidence|Use|
|---|---|
|results/image-manifest.txt, phase7f/broker.yml|Build identity and broker correction|
|phase8a/evidence.txt|Earlier worker activation|
|phase8b/grounding.txt, live.json, fallback.json|Grounding and throttling|
|phase8c/storage.log, evidence.txt|Mounts and prior search results|
|phase8e/audit.txt, insights.json, recovery.json, resolution.json|Historical incident and fallback artifacts|
|phase8e-final/deployed, final.txt, broker-checks.txt|Final baseline, prior 401/409/405 controls and 200 health/diagnostics|
|Phase 9 tables and findings above|Live observations summarized here. No raw production dumps copied.|

Inspect historical files locally on the VM. Earlier IDs and temporary flags are historical only. Do not run evidence scripts that overwrite files.

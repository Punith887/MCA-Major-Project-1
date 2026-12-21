# AIOps handover

## 21 December 2026 | Comparison work

Base 5b59870. Retain [Phase 14C acceptance](docs/CORE_ACCEPTANCE.md) and checkpoint 56fd1b7. Production release closed. VM reboot deferred at the no-cost limit. Salon paused.

The previous live attempt lacked a confirmed activation. The precise cause remains unknown. The revised UI separates selection from confirmation. The API checks armed status again and audits rejected sustained attempts. No live fault is authorized.

The comparison exercise uses two independent fault windows in the isolated Phase 13C harness. A restricted relay admits one restart for the disposable runtime only. Recorded manual actions are script-driven. Owner authorization, fault injection and measurements are setup and instrumentation. Advisory generation is independent of the recovery gate and defaults off.

## Measured pair 4172a7a7-4c48-4abf-98b8-15a69b8a4ee2

[Archived trial evidence](backend/app/evidence/comparison.json). Both windows used the same disposable MiniShop copy, sustained checkout fault, 15-second Prometheus scrapes, and 23 journeys at five-second spacing. The manual script invoked detection at 20 seconds and cleared the fault. AIOps sampled repeated private probes to meet the three-delta policy, then used one preauthorized restart. Manual actions were detect, stop and resolve. Counts exclude setup and authorization. This is one controlled pair with different remedies, not a human response benchmark.

|Mode|Detection|Detection to verification|Sampled downtime|Successful journeys|Checkout p50 / p95 ms|Interventions|
|---|---:|---:|---:|---:|---:|---:|
|Manual DevOps|20.04 s|40.94 s|20.00 s|19/23|43.69 / 46.67|3|
|Intelligent AIOps|15.48 s|83.27 s|60.00 s|11/23|44.74 / 59.66|0|

Audit IDs 13 and 57 are scoped to the disposable database. Two automated cart attempts failed in transport, leaving 21 checkout attempts. Timing includes unsuccessful HTTP responses. Three new scrape timestamps over 30 seconds confirmed recovery with zero post-restart probe errors and successful health and checkout checks. The relay recorded one 204. It also logged a disconnected response write, so the test relay now skips empty 204 bodies. No retry is permitted.

The isolated automatic investigation recorded HTTP counter evidence, three HTTP errors in six client-observed log entries and one KB reference. It used deterministic generation inside the internal network. A separate bounded Gemini replay of the measurements, aggregate counts and topic verified E1 with gemini-3.1-flash-lite. It did not transmit raw logs, credentials, article text or incident prose. No end-to-end external generation is claimed inside the isolated network. Set AUTOMATIC_INVESTIGATION_ENABLED only in an authorized environment. Project deterministic-only policy takes precedence, one process slot and a five-minute per-owner cap apply, and shared logs require admin authorization and resource binding.

Open Operations as an admin and expand View isolated GCP comparison. Project reports use an owner-filtered database query. The archived pair is read-only, separate from project activity. Browser checks passed at desktop and 390 px, including cross-account denial and historical unknown attribution. New authenticated audit entries snapshot the authenticated name, and automatic workers use system labels. The detector settings comparison excludes actor metadata to preserve idempotency. Focused API suites passed after this correction. The historical live fault cause remains unknown and no live retest occurred.

## Integration following a80eb07

The local knowledge retriever now ranks up to 200 owner-scoped non-archived articles with direct incident links first, BM25 term weights and concept-based recall. Top five results retain revision IDs, matching reasons and attestation status. Model inputs still exclude article prose. No vector service is provisioned.

Kubernetes is offline only. Render with kubectl kustomize deployment/kubernetes. Use a separate cluster, preloaded reviewed backend and frontend images, a migrated database, aiops-runtime secret, internal Prometheus and a NetworkPolicy-capable CNI. Backend emergency stops are explicit. The frontend build accepts reviewed NODE_IMAGE and NGINX_IMAGE references and uses /api on the same origin. The service is internal with ingress restricted to aiops-gateway. No cluster context or deployment authorization exists here.

Eight ranking and knowledge tests passed after removing double credit for exact domain terms. Kustomize rendered seven resources. Nginx configuration validation passed with a non-root, capability-free, read-only fixture using nginx:stable-alpine at sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce. The Kubernetes images and cluster rollout remain untested. Do not apply these manifests to production.

## Browser and release status

The Vite production build and all 26 AI Insights frontend tests passed. Chromium exercised the drawer and 12 protected pages at widths of 360 and 768 px in the isolated project. No document-level horizontal overflow was observed. These checks cover the test records, not every user dataset.

The manual GitHub verification job requires a protected branch, staging-verification environment, Linux self-hosted runner labeled aiops-verifier, GHCR read access, GitHub CLI and CATALOG_BUILD_WORKFLOW. Repository owners must configure branch and environment protection. No secret, runner, repository permission, package publication or paid job was created. Signed GHCR validation and Kubernetes runtime validation remain pending. Keep production at its existing checkpoint. No VM reboot.

Regression entry points include tests/controlled_recovery/paired.py (restricted to the disposable auto13c harness), backend/tests/comparison_browser.py, backend/tests/responsive_browser.py and backend/tests/test_ranking.py. Run browser checks with the phase14c fixture described in docs/CORE_ACCEPTANCE.md. Never point the test fixtures at production. The comparison data is observational and no policy changes are justified by one trial.

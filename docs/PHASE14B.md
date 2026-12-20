# Phase 14B | 2026-12-20

This is the initial checkpoint. See [the follow-up validation](PHASE14B-SALON.md) for the built-in adapter, application and isolated rollback results.

Isolated monitoring PASS. Live onboarding and delivery BLOCKED. Base checkpoint 56fd1b7 stays in history. Production still runs the Phase 14A images.

## Provenance and scope

The prior Deployments view listed project releases only. Settings owned monitor registration and CI accepted reports for a single staging project. No Salon project, approved image or deployment record was assumed.

The original 123-file archive has unknown upstream history. SHA-256 of archive.sha256 is 45a075c206a1ac216ab26ce43b62b151a86a99fb48db8078a9fae5a36e400f44. It covers the original .gitignore before replacement. Pattern scanning flagged Firebase client configuration, contact-like values and sample data. Binary media and embedded data have no comprehensive clearance. The local Git allowlist excludes the original application, design files, configs and seeds. The owner approved a private push of the sanitized harness, configuration and hash inventory to Punith887/aapkasaloon. Confirmed private main d59e43699c7494689aecd634b050f2c6376daa5d is a new baseline.

## GCP evidence

- Built an isolated Node image from that Git archive. The root filesystem was read-only with capabilities dropped, no Docker socket, 0.5 CPU, 384 MiB RAM, 64 PIDs and restart off. The internal network reached salon on 8012. Host loopback was unreachable. No public listener was requested.
- Synthetic in-memory tenants only. Only GET health and metrics passed the route guard. OTP POST returned 403. No real payment or notification flow ran. Firebase emulator config and deny-all Firestore rules are prepared. Emulator execution, real Firebase and business workflows remain untested.
- Docker health passed. A separate Prometheus returned salon_health_checks_total 11. A bounded Docker log sample pushed to isolated Loki returned HTTP 204 and the query returned the matching health event and commit. Continuous Alloy ingestion remains pending.
- The isolated SQLite API registered and sampled the real runtime b833656bb87d using the opt-in Docker hostname, service and commit profile. The full ID stays in operator configuration. A short hostname is weaker than full runtime identity and is only for monitoring. A second owner saw neither resource nor history. The legacy CI test recorded the running staging version and verified it against live isolated health. These test rows were ephemeral.
- Four backend tests and four UI tests passed. The extended real release check passed separately. UI history used fixtures. TypeScript emitted no diagnostics. The offline release profile test passed. No end-to-end protected deployment or rollback ran.
- GCP salon14b log SHA-256 values
  - resume.log 4ba54838da814a8d5fbddd3a0a777f68d5a998c2f35f8d27cac69fa46ca6bed9
  - ui.log a147a035a0ce380b0656377908cece2a80e5c802385aac87fbf499e94c74a8db
  - api.log (extended isolated case) 2f6c83d2c062ae2cebc59f636f21d77e5afdb0629858a626b7fb1a5a5372adde
- Stopped all three test containers. MiniShop stayed healthy, production targets 5/5, STOP present, restart and autonomy off, no enabled grant, fault disarmed, relay disconnected.

## Protected staging contract

One application per dedicated RELEASE_PROJECT and CI configuration. Never reuse MiniShop's project. RELEASE_CATALOG is an operator-provided JSON array of Candidate objects defined in management.py. Each binds a name, service, HTTPS GitHub repository, full commit, matching immutable GHCR image, isolated-http-v1 profile and validation SHA-256. Retain earlier verified candidates for rollback. Registration records owner consent separately from monitor binding. Only queued jobs create pending release rows. The current owner must approve each deployment. STOP blocks execution and claims expire after five minutes.

Protected CI must check out the approved GitHub SHA, verify build provenance and test the exact image in isolation. Only trusted CI may write VALIDATION_DIR. Each file is named by its content SHA-256 and contains the exact repository, commit, image, profile and service plus isolated, health and monitoring fields each equal to passed. A digest alone cannot establish provenance. No verified registry artifact or protected runner is provisioned here.

The existing release-ci.py claim path checks that evidence and supplies a fixed internal Node Compose specification on stdin to a protected absolute CATALOG_ADAPTER. Its sole argument is the candidate key. The adapter must enforce staging isolation, wait for health and report a real exit code. The API independently checks service and commit at RELEASE_HEALTH_URL. Do not give the API a daemon socket. Legacy --version reports are rejected in catalog mode. Uncertain exits require reconciliation. Deployment and rollback permissions remain off by default.

Live registration, production deployment and publishing an image require separate authorization. Configure DOCKER_MONITORS with project, service, full runtime and operator health URL. For the Salon harness also pin hostname_version to the tested commit. Schedule app.monitor_apps and provision scoped scraping and log shipping before claiming ongoing monitoring. No live configuration was changed.

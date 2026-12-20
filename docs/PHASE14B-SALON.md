# Phase 14B follow-up | 2026-12-20

Isolated delivery PASS. Live rollout BLOCKED. This extends 31378dd and private Salon d59e436. No previous production deployment or evidence was replaced.

## Application

The private Salon repository now includes the sanitized React/Vite and Express source at 25ccf4678b1d7e70b40b8673deb15b758c9a6c06. Commit eba715f records the emulator rules used for the browser check and the run instructions. The new image was built from the earlier code commit and tested with the revised rules loaded externally. Credentials, original media, Firebase configuration and customer seeds stayed out of the additional source. Pattern scans do not guarantee exhaustive clearance.

On aiops-server-01 a Firestore emulator on an internal network served demo-salon on port 8088. Anonymous writes returned 403. The initial browser probe exposed a denied snapshot read. Narrow reads for the synthetic shop configuration and connection check resolved it. Chromium rendered the landing page and opened the Demo Studio booking preview without page errors. The Express public endpoint returned 10 services and 8 staff. Health returned ok, firestore-emulator and the exact Git revision. Port 8012 was internal only. OTP, notifications, payment execution, real authentication, booking writes and production Firebase were outside this read-only build.

## Registry and release evidence

GCP loopback registry 127.0.0.1:15012/punith887/aapkasaloon. Images were pushed and pulled by digest, with revision labels checked. The old harness was relabeled for the rollback fixture.

| Revision | SHA-256 registry digest | Isolated release |
|---|---|---|
| d59e436 | b0d1ac32199522626702667b7a82106c129527cc935c5e40d668ca556470f4bc | 6e250fd7-a82e-400f-8fbc-59bb897d1ec2 |
| 25ccf46 | a1a63ee633180db421c4dc0717d2a07f6a041bac7f4ef739940c7ba4d92539a3 | f96d909d-feb4-48ba-83f6-1a21b05c09bd |
| d59e436 rollback | b0d1ac32199522626702667b7a82106c129527cc935c5e40d668ca556470f4bc | 577e4f1a-8879-404e-8b81-a371df741d33 |

- GCP salon14c/release2.log SHA-256 35c195c99834d97e68e60202b6277a6279d8e478893652ca08eb1a1c0d478c30. FastAPI TestClient used fixture owners and a disposable SQLite database. The first fixture lacked a disabled control and stopped at the queue assertion. The corrected fixture explicitly blocked deployment before allowing staging in that database alone. The production control never changed.
- The protected host worker exercised the real claim, activation, authorization and report path via an isolated test bridge. All three releases verified by HTTP. The other owner saw no history or integration. The final running image matched the prior digest. No production release rows were written. Evidence files were assembled for this test from the two validated builds. They are not signed attestations.
- Replaced instances initially exited 137 on timeout. The adapter now uses Docker init. Separate shutdown probes on both images finished in under 0.3 seconds with SIGTERM exit 143 and no OOM. The full sequence was not repeated after this change.
- Alloy continuously read only the preview container JSON log mounted read-only. Loki returned 46 health events over about 473 seconds. The isolated collector used the fixed preview instance. Rotation and rebinding across future container replacements require operational wiring.
- Focused tests passed for STOP and replay protection, UI selection of another compatible service, Salon history and adapter rejection of foreign projects, networks and digests. The prior monitoring checkpoint covers Prometheus. Production retained 5/5 targets, healthy MiniShop with its original start time, STOP, recovery and restart off, no active grant, fault disarmed and no relay. All temporary validation services were stopped.

## Protected worker contract

This supersedes the external CATALOG_ADAPTER path described in the earlier checkpoint. Use a trusted operator-installed Linux worker with immutable local code, isolated from repository build jobs. Never run a repository checkout as a privileged job. The API, frontend and application receive no Docker socket. The privileged worker needs Docker CLI authority on the staging host. No shell, Docker flags, build paths or commands come from the UI.

Configure one dedicated staging project per service with RELEASE_PROJECT, RELEASE_TOKEN, RELEASE_CATALOG and RELEASE_HEALTH_URL on the API. The worker uses RELEASE_API (HTTPS management base), RELEASE_TOKEN, CATALOG_SERVICE, CATALOG_PROJECT, CATALOG_REPOSITORY and VALIDATION_DIR. The default registry is GHCR. Loopback is accepted only for the test API. Use the candidate and trusted evidence format in PHASE14B.md. Preload the exact digest on the worker. Provision an internal network named isolated-<service> and health DNS staging-<service> on port 8012. Keep the API health probe on a network that can reach the approved service.

Only the isolated-http-v1 Node health contract is supported. Each immutable image needs the exact exec-form check in release-ci.py, an OCI revision label and no declared volumes. Operators retain previously verified entries for rollback. The owner registers a candidate and explicitly approves each change in Deployments. The worker rechecks the scoped owner claim, STOP and five-minute expiry before the switch. Each switch authorization is single-use. The API verifies both service and commit. Network or daemon failures require manual reconciliation. No automatic recovery is enabled.

## Production boundary

Separate conditional approval was received for monitoring registration after durable storage and runtime binding, and for production after readiness. Production still runs 80fbd55 at the preserved 56fd1b7 checkpoint. The live API has no staging project, catalog or Docker monitor bindings. It predates the hostname profile. No approved production switch is implemented by this staging worker. Do not bypass STOP or substitute the synthetic preview for a live customer service.

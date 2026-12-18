# Controlled MiniShop restart

Phase 12A/12B is opt-in. Leave compose.gcp-restart.yml out of the default stack. Never reuse a read-only credential. The existing preparation action remains non-mutating. No model can dispatch requests.

## Release prerequisites

- Back up and verify the database before migrating to 20261217_0009. This widens two constraints. Leave the schema in place if rolling back with restart history. Downgrade deliberately refuses incompatible records.
- Review the resolved Phase 11 configuration with the restart overlay appended. Retain the read-only broker, project UUID, resource UUID, full container ID and MiniShop Compose labels. Verify backend access to MiniShop on 8010 and Prometheus. A Docker restart preserves the container ID. Replacement requires a separately reviewed binding.
- Build the dedicated broker using the specified Dockerfile. Supply RESTART_TOKEN_FILE with an independent random 32-byte hex credential readable by both services, RESTART_STATE_DIR writable only by broker UID 10001, RESTART_CONTROL_DIR as a broker-readable operator-owned directory, and RESTART_SOCKET_GID. Persist the SQLite claims across broker replacement. The daemon socket confers host-level privilege even with a read-only mount. Keep it off the backend. Expose no broker port. Review broker image and mounts before granting access.
- GCP_RESTART_ENABLED defaults false. Only enable with explicit authorization. Both backend and broker must opt in. A project owner with an active admin or DevOps role must select a current incident, approve the proposal with a reason and separately trigger execution. The UI requires typing RESTART. The default execution is a dry-run, which consumes the proposal.
- Emergency disable cancels pending, approved and running requests. Placing STOP in RESTART_CONTROL_DIR also blocks broker dispatch. Neither can undo a Docker request already accepted. Inspect the actual runtime and reconcile expired executions before clearing a stop. Never replay an uncertain dispatch. Broker cooldown defaults to 300 seconds and backend cooldown applies after completion.

## Recovery semantics

The broker checks the pinned identity before and after restart. The backend records the changed Docker start epoch and verifies it during polling. It requires HTTP health and checkout health, fresh Prometheus up and process start, zero controlled probe errors and at least three distinct samples spanning 15 seconds. Default deadline is 120 seconds. The execution retains the evidence. Confirmed recovery acknowledges an open incident for operator review. Unverified recovery escalates an unresolved incident to critical. No automatic incident closure or action retry.

## Isolated evidence

2026-12-17 GCP. 31 backend tests and nine frontend tests passed. A separate disposable PostgreSQL, MiniShop, broker and Prometheus exercise migrated to head. Concurrent execution produced one Docker 204 and one admission conflict. Four samples verified the new epoch. Replay, cooldown, role checks, stale binding, emergency stop and simulated recovery failures passed. No production access or release build. The test relay further restricts Docker access to one disposable container. The production socket configuration and combined release remain untested.

For reproduction stage the changed sources, tests/controlled_recovery, backend/tests/{conftest,test_incident_api,test_remediation}.py and monitoring/docker-stats/transport.py in a fresh private /tmp/phase12- directory suffixed with 12 random lowercase hex digits. Run bash tests/controlled_recovery/run.sh from that directory on the isolated Linux validator with the cached images referenced by the script. Remove the private staging directory after checking cleanup.

## Supervised live checkpoint

On 2026-12-17 from 19:35:25 to 19:36:14 UTC, release fdca2ed recorded one operator-approved MiniShop restart (Docker 204). The start epoch advanced. Three Prometheus samples spanning 30 seconds showed up=1, both HTTP checks returned 200 and the probe error counter stayed at zero. The execution succeeded and the incident was acknowledged. The final audit recorded one entry per transition including runtime rebound and recovery verification. The window has a restored marker.

Historical GCP evidence in phase12-fdca2ed/window3 includes audit-final (SHA256 04d07a6d18d8bc377bcba80c6b657de201bfa5712d9a4b254211cdc41dc3d846) and outcome (SHA256 012bfa03ac21a28e093603d245dfdd4bf259316e1ebc54fe18183f9b6678ad20).

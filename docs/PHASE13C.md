# Phase 13C sustained MiniShop demonstration

Isolated validation passed. Production deployment and live execution require separate approvals. No change to the recovery policy, incident rule or detector interval.

## Controls

The optional compose.gcp-demo.yml overlay follows compose.gcp-http.yml. Keep GCP_DEMO_ENABLED and GCP_SUSTAINED_DEMO_ENABLED false and emergency disable and broker STOP active during deployment. Supply a dedicated non-root GCP_DEMO_SOCKET_GID, a private external gcp_demo_socket volume with root directory owned by MiniShop UID 10001 and that group, mode 2710, and a separate random GCP_MINISHOP_SECRET_FILE readable only by the two services (0440). Never reuse restart credentials. Mount the directory read-only on the backend. Verify the inherited socket group and mode 0660 after startup. Group configuration suppresses the loopback demo listener. No public demo port or Docker socket is required for fault control.

Only a current project owner with an active admin or DevOps role can request sustain on the existing demonstration-fault API. Both service flags, a pinned current resource, explicit verified mode and current detector baseline are required. The new action uses one in-memory checkout_http_500 fault. Real checkouts fail and each actual private POST probe returns 500 until reset, process restart or the 120-second monotonic deadline. No counter is manufactured. The 60-second activation cooldown remains. Stop fault clears both effects even when new activations are disabled. Emergency remediation STOP blocks dispatch independently. Use both stops on abort.

## Live run plan after separate approval

1. Require an exclusive maintenance window. Checkouts fail for all users and process restarts clear carts. Snapshot the OFF release, configuration, resource bindings, mode, history and broker claims. Verify a protected database backup, rollback images, 5/5 targets and worker health. MiniShop replacement requires fresh reviewed resource, detector, ML, prediction, logs and broker pins. Establish a fresh HTTP baseline. Verify 15 s detection and scrape intervals, 300 s cooldowns, no running execution and an unused hourly budget.
2. Before enablement prepare an independent 480 s watchdog and a one-use MiniShop relay. Require the exact project, runtime, labels, owner grant, autonomous proposal, three cycle IDs, active execution and deadline. Exclusively persist the used marker before forwarding. Permit only pinned inspection and one restart with timeout 5. Never expose a raw Docker socket to either application. Do not reuse the manual Phase 12 authorization query or the test relay in production.
3. With execution approval only, enable the reviewed private controls and switches. Select Manual DevOps, verify paused and start the recorder with a healthy baseline. Confirm sustained activation once. Send one private probe every 5 s for 20 s, verify actual 500s and no execution. Switch to Intelligent AIOps. The owner must separately authorize one automatic restart on the current resource. Continue probes only until admission or 110 s from activation. Do not repeat activation or manually run detection during the evidence window.
4. Require three consecutive scheduled positive deltas from one epoch after authorization, each gap at most 30 s. Check one relay 204, one execution, same container and a new epoch before expiry. Deny further writes while preserving inspection. Require at least three distinct healthy samples over 15 s, both HTTP checks 200, fresh Prometheus up and zero probe errors. Record at least 15 s of customer traffic after verification. Abort on drift, lost supervision, missing evidence, timeout or uncertain dispatch. Never replay. Classify expiry before restart separately.
5. Restore physical STOP, cancel the fault, disarm any unused grant, restore global disable and all optional switches OFF. Remove temporary relay access. Restore the original socket-free configuration and reconcile replacement runtime pins. Verify historical records, worker success, targets, authentication, Gemini, Loki and no running execution. Preserve claims and audit evidence. Use reviewed OFF rollback images if needed.

## Isolated GCP results

On 2026-12-18 run.sh auto13c used cached images, disposable PostgreSQL and MiniShop, a restricted single-use Docker relay and real 15 s Prometheus scrapes. The fixture substituted the pinned container ID for host-wide discovery, called the owner route handler directly and drove the real detector tick from the harness. Browser and live authentication were outside this run.

Three qualifying samples had 15 s and 15 s gaps. Manual mode had no execution. First detection took 20.61 s from the first probe 500, including the manual interval, and 0.14 s after switching. Admission occurred at 66.71 s. One Docker 204 led to three verified samples, 37.85 s from admission and 104.55 s total. Duplicate and budget checks passed.

| Window | Successful checkouts / attempts | HTTP errors | Transport errors | Checkout p50 / p95 ms |
| --- | --- | --- | --- | --- |
| Baseline | 3/3 | 0 | 0 | 43.39 / 54.08 |
| Manual subset | 0/4 | 4 | 0 | 43.45 / 45.31 |
| First failure through verification | 7/20 | 13 | 1 | 43.59 / 45.50 |
| After verification | 3/3 | 0 | 0 | 44.79 / 44.81 |

The incident window includes 21 journeys and overlaps the manual subset. Latency includes HTTP error responses. Small samples demonstrate behavior only. Additional isolated tests verified expiry, cancellation, one-shot behavior, unauthorized rejection and group-only socket access using UID 19014. Both cached services normally run as UID 10001.

## Recorder

Use tests/controlled_recovery/phase13c.py with a private events.jsonl and --approved-live-traffic only during an approved window. One synthetic journey per 5 s, at most 96, no retries. Create events.stop to stop the next request. Save cycle IDs, timestamps, proposal, execution health samples, broker receipt and watchdog events. Use synchronized Unix seconds in timeline.json for first_probe_500, first_detection (first positive cycle finished_at), admitted (execution started_at), new_epoch (health.started_at) and verified (successful execution finished_at). Run python phase13c.py events.jsonl --timeline timeline.json offline. Keep incomplete runs as raw evidence without a verified timestamp.

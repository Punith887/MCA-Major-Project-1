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

# Demo readiness â€” 22 November 2026

Overall: **BLOCKED for the full autonomous recovery demonstration.**

| Phase | Status | Evidence / remaining work |
| --- | --- | --- |
| Runtime and backup | PASS with limitations | Eight project containers running; seven with health checks healthy at latest check. Collector initially timed out then recovered. Source archive and PostgreSQL custom dump created; dump listing verified, restore not tested. |
| MiniShop registration | BLOCKED | Current runtime f425f5a7b472394792bb00fe425beb01225251e66667df7bfdea11a69670bcc9 is not registered. Project-owner login required. Register the replacement ID if deployment is approved. |
| Shopping | PASS | Live three-product catalog, add headphones, simulated INR 999 checkout succeeded. |
| CPU/RAM | PASS | Fresh MiniShop telemetry in Prometheus. |
| HTTP metrics | FAIL live; PASS source tests | Live scrape crashes on an empty histogram bucket. Fix tested and image built; replacement approval pending. |
| Private fault safety | PASS source tests; BLOCKED live | Emergency disable bypasses exhausted request budget in fixed source. No live fault activated this session. |
| HTTP incident pipeline | BLOCKED | Not implemented; finish P0 first. |
| AIOps ON/OFF recovery | BLOCKED | Not implemented. Existing remediation is simulation only. |
| Dashboard additions | BLOCKED | Existing monitoring/anomaly/incident UI retained. Autonomous Operations is a placeholder. |
| Audience LAN | BLOCKED | No exposure approval; phone and audience tests not run. |

Changed application files: [MiniShop app](../minishop/app.py), [tests](../minishop/tests/test_shop.py).
No database writes, migrations, network changes, or running-container replacements were performed.
Built image: `mca-major-project-1-minishop:latest`; old image retained as `minishop-rollback:20261122`.
See [tests](TEST_RESULTS.md), [runbook](DEMO_RUNBOOK.md), and [rollback](ROLLBACK_GUIDE.md).

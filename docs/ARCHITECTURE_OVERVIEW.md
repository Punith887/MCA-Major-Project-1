# Current local architecture

React on loopback 5173 calls authenticated FastAPI on loopback 8000.
Project-owner scoping protects resources, anomalies, and incidents in PostgreSQL.
Container registration uses fresh Prometheus identities and creates a new resource
for each runtime; historical resources must remain intact.

The Docker stats broker exposes fixed inventory/statistics operations to a bounded
collector. Prometheus scrapes that collector every 15 seconds. Existing CPU/RAM
history feeds Isolation Forest and the existing anomaly-to-incident workflow.

MiniShop serves shopping on container 8010 (host loopback 8011), metrics on private
9100, and optional bearer-authenticated demo controls on container loopback 9110.
These listeners share the in-process metrics registry. Carts and counters are
in memory. A controlled probe consumes one armed failure; it is already unarmed
after that response. Later disable must not be described as repairing an ongoing outage.

Existing remediation plans are audited simulations with no executor.
HTTP error incident ingestion and automatic recovery are not currently implemented.
Any future integration must keep controls private, use a narrowly allowlisted
action, audit attempts, verify health, and distinguish HTTP rules from ML results.
No Alertmanager or HTTP alert rule was found in the inspected Prometheus configuration.

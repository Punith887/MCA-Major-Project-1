# Centralized logging source implementation

This directory prepares private Loki and Alloy integration. Neither service has
been started. No application image was rebuilt or replaced, and no live database
was modified. Search is disabled by default. There is no forecasting work here.

## Application events

[structured_logging.py](../../minishop/structured_logging.py) is the single shared,
standard-library implementation. The backend image copies it into the `minishop`
namespace; MiniShop imports it locally. Existing Docker build contexts remain valid.
Use one application process per log file; rotation is thread-safe, not multiprocess.

JSON includes UTC timestamp, service, environment, severity, event ID, locally
generated request/trace IDs, method, route template, status and duration. The trace
ID identifies this request only; distributed tracing is not implemented. Incoming
IDs are intentionally not trusted. Completed responses expose `X-Request-ID`.
Unhandled exceptions retain existing HTTP behavior; the outer ASGI error handler
may return its 500 without that response header, while the log retains its ID.

Request bodies, raw URLs/query strings, cookies, headers, IP addresses, exception
messages and traceback locals are excluded. Known secret keys and common secret
text patterns are redacted; this is defense in depth, not permission to log arbitrary
user content. Only bounded contextual fields are allowed. Uvicorn raw access logs
are replaced; server errors omit traceback text. Existing worker warnings and
MiniShop fault lifecycle events use the structured sink. Other third-party logger
names are not automatically collected.

With `LOG_FILE` unset, events go to stderr. A configured file rotates at 2 MiB with
two backups (approximately 6 MiB per source). File failures drop events rather than
break requests or print sensitive logging error diagnostics. Collection continuity
is therefore never assumed. Configure volume permissions before application startup.

## Authorization and APIs

`LOG_SOURCE_RESOURCES` is an operator-provisioned JSON mapping from `backend` and/or
`minishop` to registered resource UUIDs. The API joins that resource to its project
and authenticated owner before contacting Loki. User registration of the same job
or service name does not grant access. There is no public ingestion endpoint or
user-editable source binding. Each deployment source belongs to exactly one project;
per-customer logs inside a shared multitenant application are outside this design.
Do not reassign a source to another project while its old logs are retained. Such a
transfer needs a separately reviewed source identity/retention migration.

Set `LOG_SEARCH_ENABLED=true` only after separate rollout approval, correct bindings,
private Loki reachability and data verification. No `.env` changes were made here.

| API | Behavior |
| --- | --- |
| `GET /api/logs` | Required `project_id`, `source`, timezone-aware `start` and `end`; optional severity `level`, `request_id`, literal `search`, `incident_id`, `page`, `page_size` |
| `GET /api/logs/anomalies` | Same source/time inputs, without content/severity/incident filters; statistical findings only |
| `POST /api/incidents/{id}/log-evidence` | Admin/DevOps owner only; JSON search inputs, fetched server-side; no caller-supplied evidence |
| `GET /api/incidents/{id}/log-evidence` | Owner-only last 20 evidence attachments |

Search spans at most one hour within the last 24 hours. Maximum 1,000 returned
events, 100 per page, ten pages; smaller pages expose at most ten such pages.
Keep the same explicit start/end/filter values while paging. Late-arriving events
can shift pages; this is bounded offset pagination, not an immutable snapshot.
`truncated` means narrow the window. Invalid records are counted and excluded.
Two simultaneous Loki reads per backend process, a five-second HTTP timeout, a
two-MiB response bound and strict parsing limit work. Loki response failures return
generic 503 errors; no remote error body is returned to users. Search strings are
escaped into server-built LogQL. Raw LogQL is not accepted.

Incident-ID search finds candidate logs on the same resource within 15 minutes of
incident detection; association does not prove causality. Attachments store bounded
event/request references and a stable event-set fingerprint in the existing audit
table. Resource then incident locks serialize retries, matching lifecycle ordering.
Same event sets are idempotent; overlapping different sets are separate snapshots.
No incident is created, merged, escalated, acknowledged or resolved. Resolved
incidents can receive retrospective evidence without changing their status.
No migration or new scheduler is necessary. Evidence may outlive raw-log retention.

## Explainable analysis

Five-minute rules identify at least five errors with a 20% error fraction, repeated
5xx responses and repeated timeout/database/connection/authentication classifications.
These rules can report observed repeated failures during baseline collection.
Median/MAD volume and new exception-class patterns require activity in at least ten
baseline minutes and a 15-minute query. Empty minutes are not invented observations.
Volume increases are informational; no automatic incident generation occurs.
Malformed/truncated responses suppress findings. Empty or sparse data reports
`collecting_baseline`, not healthy. Classifications are hypotheses about event type,
not root causes. This stage does not collect Docker lifecycle or Windows event logs.

## Prepared services and approval gates

[compose.logging.yml](compose.logging.yml) is an unapplied overlay. It adds no host
ports and uses an internal network. Alloy mounts only sanitized source volumes
read-only; neither new service mounts the Docker socket. The backend startup command
bypasses automatic Alembic execution. The Grafana datasource is only an example,
not installed provisioning: direct Grafana Loki access bypasses application project
checks and must remain operator-only. Connecting Grafana to the logs network needs
separate reviewed configuration.

Before deployment, select reviewed pinned image digests through `LOKI_IMAGE` and
`ALLOY_IMAGE`; validate configurations with those exact binaries. No images were
pulled for validation. Pre-provision the external volumes with appropriate ownership
and enforceable disk quotas: suggested 2 GiB for Loki, 16 MiB for each application
volume and 16 MiB for Alloy positions. Ordinary Docker named volumes do not impose
these quotas. If quotas cannot be supplied, deployment remains blocked pending a
reviewed storage guard. Retention alone cannot bound disk use.

Loki uses TSDB/filesystem storage, 24-hour compactor retention, bounded queries,
0.1 MiB/s ingestion rate and a one-MiB burst. Alloy reads the active files and keeps
positions; finite retries and no write WAL bound buffering. Rotation during an
extended collector outage can lose events; there is no exactly-once guarantee.

Planning limits: Loki 384 MiB/0.5 CPU, Alloy 128 MiB/0.25 CPU. These are ceilings,
not measured working sets or proven adequate sizing. Application rotation adds
about 12 MiB of files in total; HTTP reads are bounded but parsing adds overhead.
No load or live ingestion benchmark has been run. Check Windows memory headroom
before considering deployment on the 8 GB laptop.

Rollback after a separately approved rollout: disable search, stop only approved
logging additions, restore prior application images/configuration and retain all
volumes and audit data. Never run a volume-removing Compose shutdown. No database
downgrade is needed. Source rollback must remove only this stage's edits because
the working tree includes earlier uncommitted work.

## Validation

Focused tests cover logging, redaction, rotation, rejected requests, ownership,
pagination/validation, malformed/oversized Loki data, query concurrency bounds,
cold starts, bursts, evidence idempotency and transaction rollback. Backend tests
use in-memory SQLite and mocked Loki in a network-disabled, read-only Python 3.13
test container. No application PostgreSQL connection/volume is supplied.

PostgreSQL concurrent evidence attachment and real Loki/Alloy parsing/ingestion
remain unverified. The Log Explorer frontend is not part of this source-only scope.
The existing automatic-detection test expecting a foreign Viewer's POST to return
404 fails because the existing role guard returns 403 first. The same failure was
reproduced with the new request middleware removed in memory; neither the guard nor
test expectation was changed.

Latest isolated runs on 23 November 2026:

| Run | Passed | Failed | Skipped | Duration |
| --- | ---: | ---: | ---: | ---: |
| Focused backend logging tests | 28 | 0 | 0 | 10.03 s |
| Backend regression excluding opt-in PostgreSQL directory | 202 | 1 | 0 | 49.50 s |
| MiniShop suite including new logging test | 26 | 0 | 0 | 1.94 s |
| Existing failing authorization test with request middleware removed in memory | 0 | 1 | 0 | 2.69 s |

Focused tests are included in backend regression totals; do not add them twice.
Each normal suite reported one existing Starlette/AnyIO deprecation warning. The
in-memory reproduction reported a pytest assertion-rewrite warning because its
harness imported the fixture module before invoking pytest. PostgreSQL tests were
excluded, not counted as skipped. Compose structural validation and editor checks
passed; no Loki/Alloy binary validators were run. No existing test was edited.

Configuration references: [Alloy file source](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.file/),
[Alloy writer](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.write/),
[Loki examples](https://grafana.com/docs/loki/latest/configure/examples/configuration-examples/),
[filesystem limitations](https://grafana.com/docs/loki/latest/operations/storage/filesystem/).

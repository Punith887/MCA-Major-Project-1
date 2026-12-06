# Read-only remediation broker

## Scope and trust boundary

Source-only implementation; tests, builds and deployment were not run. All Phase 1 monitoring lifecycle changes are preserved. This is not a restart broker.

The existing backend approval, ownership/role checks, emergency interlock, durable execution claim, cooldown, cancellation and audit finalization are unchanged. The broker credential is service authentication, not a replacement for these application checks. It permits only health/diagnostics reads; possession cannot enable infrastructure mutation. Never expose the credential to users or the frontend.

The new unprivileged broker connects only to the existing reduced-data stats Unix socket. It has **no Docker socket**, host network, database connection, shell/command endpoint or mutation transport. The existing root stats broker remains the sole Docker reader; its new fixed `GET /minishop/identity` endpoint bypasses its five-second cache, applies existing Compose/one-off/service filters and rejects ambiguous MiniShop inventory.

The operator-owned binding file independently pins the application project UUID, resource UUID, full runtime ID and Compose scope. The broker never learns/rebinds these from requests. The project UUID records the operator's reviewed database association; the broker does not independently query the application database. Operators must verify that association before provisioning the file. Runtime/service/Compose identity is independently verified against fresh reduced Docker inventory before and after each snapshot. Any replacement or state change rejects the snapshot. Existing resource records must not be renamed to conceal a replacement.

## Protocol and bounds

Only authenticated GET requests to:

- `/v1/minishop/health?resource_id=<UUID>&runtime_id=<64-lowercase-hex>`
- `/v1/minishop/diagnostics?resource_id=<UUID>&runtime_id=<64-lowercase-hex>`

Authorization is a constant-time comparison against `Bearer <file-token>`. Unknown methods/endpoints, extra/duplicate parameters, wrong resource/runtime bindings, duplicate authorization headers, request bodies, transfer encoding and upgrades are rejected. Incoming request line plus headers are bounded to 8 KiB, socket idle timeout is one second and a four-second wall timer closes the client connection. Processing is sequential with a four-connection listen backlog, not an unbounded thread pool.

All reduced-socket requests share a three-second absolute deadline (or the remaining client-request budget, whichever is shorter), with one-second socket timeouts and socket shutdown at the remaining deadline. Each upstream response is bounded to 16 KiB. Client responses are at most 8 KiB; errors are generic and access logging is suppressed. Redirects are not followed and encoded upstream bodies are rejected. The backend executor also rejects encoded responses and enforces its existing 8 KiB response limit; the remediation service retains the ten-second default deadline covering both inspections.

Health requires Docker's explicit healthy status AND running state. Missing/starting health checks are not healthy. Diagnostics expose only validated memory usage; CPU is null because a single counter snapshot cannot establish utilization. No names, environment, mounts, logs or arbitrary labels escape. A successful read does not mean recovery occurred. Restart preparation still only reads; actual restart remains hard-disabled.

## Operator activation (later authorized GCP session)

1. Review [GCP deployment](../deployment/gcp/README.md) and [controlled remediation safeguards](CONTROLLED_REMEDIATION.md). Preserve the current release, database backup, configuration and audit history. Use the existing registered MiniShop resource and project; do not alter accounts or data directly.
2. Confirm the resource's project UUID and full current runtime identity through authorized application inventory and trusted Docker inventory. Create a protected external JSON file with exactly these fields (replace placeholders):

   ```json
   {
     "project_id": "<existing-application-project-uuid>",
     "resource_id": "<existing-minishop-resource-uuid>",
     "runtime_id": "<full-64-lowercase-hex-container-id>",
     "compose_project": "mca-major-project-1",
     "service": "minishop"
   }
   ```

3. Generate a cryptographically random token (at least 32 random bytes encoded as unpadded URL-safe base64). The accepted file contains 43–128 characters from letters/digits/underscore/hyphen, optionally followed by a newline. Keep it outside the repository. Broker and backend must mount the same file. Bind-mounted Compose secret ownership is controlled by the host: make both secret files readable by UID/GID 10001, not world-readable (for example root:10001 with mode 0440). Do not print secret contents or use a token in environment variables.
4. Configure external file paths `GCP_REMEDIATION_TOKEN_FILE` and `GCP_REMEDIATION_BINDING_FILE`, and matching `GCP_REMEDIATION_RESOURCE_ID` / `GCP_REMEDIATION_RUNTIME_ID`. Layer [the read-only override](../compose.gcp-remediation-readonly.yml) onto the standalone GCP configuration and other reviewed overlays. It preserves the backend command/migrations and existing networks.
5. Review the merged configuration before building/deploying in a separately authorized session. Build the changed restricted stats image and new broker image; an old stats image lacks the fresh-identity endpoint and will fail closed. The new broker runs as 10001:10001, with a read-only root, dropped capabilities, bounded resources, only a read-only stats-socket volume, and a private internal network shared with the backend. It publishes no ports. Confirm the existing stats socket is group 10001/mode 0660 and its directory is traversable.
6. Start with `GCP_REMEDIATION_READONLY_ENABLED=false` and `GCP_REMEDIATION_EMERGENCY_DISABLED=true` (the override defaults). Check secret readability, broker startup, private DNS and authenticated read responses. Missing/invalid broker secrets prevent broker startup; missing/invalid backend file secrets clear the token and disable its executor, never falling back to an inline token.
7. Only after manual validation, deliberately set the read-only flag true and global emergency flag false. Project emergency stops remain effective and must be reviewed through the authorized API. Create and approve a fresh health/diagnostics proposal through the existing workflow. Execute a dry-run first, then use a separate approved proposal after cooldown for a real read. Verify execution/audit records, health timestamps, redaction, and `infrastructure_changed=false`. Never attempt to enable restart.
8. Container replacement requires a new registered resource or explicitly reviewed current binding, matching backend pins, and a new operator-reviewed manifest. Do not automatically migrate approvals or reuse stale proposals. Rotate credentials and restart/recreate both consumers to reload files; settings and broker bindings are read at startup.

## Validation commands (not executed)

Use the existing isolated backend test environment, never the production database. From the backend directory:

```sh
PYTHONPATH=.. pytest tests/test_readonly_broker.py tests/test_remediation.py
```

The new tests exercise real policy implementations with fake Docker inventory, a bounded loopback HTTP server, and MockTransport executor integration. They cover authentication-before-I/O, method/path/framing denial, fresh inventory, foreign labels, duplicate MiniShop identity, replacement races, unknown health, deadlines, byte limits, file secrets, application approval/cooldown/audit behavior and restart hard-disable.

Run existing restricted stats tests separately using their [validation guide](../monitoring/docker-stats/VALIDATION.md). Later GCP validation must additionally confirm actual UID permissions, Compose network isolation, secret mounts, pinned images and cross-process emergency-stop behavior. No production readiness is claimed from static inspection.

## Rollback

1. Set the global emergency stop and disable read-only execution; retain project emergency controls and all audit/execution records. Already-sent reads may finish, but existing cancellation/finalization guards remain authoritative.
2. Stop/remove only the read-only broker service and remove its override in the next approved deployment. Never delete shared stats volumes, application resources or database records. No migration was added.
3. Restore the previously reviewed stats/backend images if needed. The fresh-identity endpoint is additive; the collector's existing protocol is unchanged.
4. Revoke/remove the unused external token and binding mounts according to local secret-retention policy. Preserve non-secret binding/release metadata for the audit trail. Do not clear cooldowns or retry historical executions. Leave actual restart disabled.

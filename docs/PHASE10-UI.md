# Phase 10 operations console

The local branch is `ui/phase10-operations`. The source checkpoint is `rollback/phase10-748678a` at `748678a`. The existing deployed image may differ from that commit. Keep its image ID for rollback.

## Validation

Run in an isolated frontend checkout on GCP with Node 22.22.2 and the tracked lockfile.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run build
npm test -- --run --maxWorkers=1 --minWorkers=1 --testTimeout=15000
```

The build runs TypeScript and Vite. A successful static build does not validate production runtime settings. Never use the default localhost API URL for an external browser.

## Release after explicit production approval

1. Use the approved checkout, environment file, Compose project name and full active override list. Record the current frontend image ID and deployment configuration privately. Verify that the candidate preserves the live API base URL, deployment label, static serving, path fallback, proxy and health check. The base GCP Dockerfile runs a development server. Use the active release configuration and verify that it serves the production bundle.
2. Verify server-side fault injection, actual restarts and automatic restart authorization are off. The UI blocks new arming and actual execution. It cannot cancel a previously authorized worker. Keep ADMIN-only log enforcement on the server.
3. In Bash, use the existing release Compose command as the array `dc` including its project, environment and override arguments. Build the frontend only with a unique tag in an additional override. Confirm the merged config changes only the frontend image. Preserve the old tag before building.

```bash
set -eu
old=$(docker inspect --format '{{.Image}}' "$("${dc[@]}" ps -q frontend)")
docker image tag "$old" "aiops-ui:rollback-${old#sha256:}"
rev=$(git rev-parse --short HEAD)
printf 'services:\n  frontend:\n    image: aiops-ui:%s\n' "$rev" > phase10-candidate.yml
printf 'services:\n  frontend:\n    image: aiops-ui:rollback-%s\n' "${old#sha256:}" > phase10-rollback.yml
"${dc[@]}" -f phase10-candidate.yml build frontend
"${dc[@]}" -f phase10-candidate.yml up -d --no-deps --no-build --pull never frontend
```

4. Verify login, logout, role restrictions, direct route reloads, dashboard timestamps, monitoring and incident evidence in both themes. Check the emergency stop is accessible without triggering it. Verify logs are denied to non-admin users. Do not run faults or restart workloads. Confirm backend and monitoring container IDs are unchanged.

## Rollback

If health, access or telemetry checks fail, use the same Compose array and saved file, then repeat smoke checks.

```bash
"${dc[@]}" -f phase10-rollback.yml up -d --no-deps --no-build --pull never frontend
docker inspect --format '{{.Image}}' "$("${dc[@]}" ps -q frontend)"
```

Compare the returned ID with the saved ID. Keep the selected override with the deployment configuration. No database changes are involved.

## Public login screenshots

[Before](phase10-ui/before.png) ? [Light](phase10-ui/light.png) ? [Dark](phase10-ui/dark.png) ? [Narrow](phase10-ui/narrow.png)

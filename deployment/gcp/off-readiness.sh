#!/usr/bin/env bash
# Called after boot with a reviewed manifest. Never refresh identity from discovery.
set -Eeuo pipefail
: "${BACKEND_ID:?}" "${MINISHOP_ID:?}" "${RESOURCE_ID:?}" "${BROKER_ID:?}"
for id in "$BACKEND_ID" "$MINISHOP_ID" "$BROKER_ID"; do
  [[ $id =~ ^[0-9a-f]{64}$ ]] || exit 2
done
guard(){
  docker inspect "$BROKER_ID" | jq -e '.[0] | .State.Running and
    (.Config.Env | index("ALLOW_MINISHOP_RESTART=false") != null) and
    all(.Mounts[]; (.Destination | contains("docker.sock") | not) and .Destination != "/run/restart")' >/dev/null
  docker exec "$BROKER_ID" test -f /run/restart-control/STOP
  docker inspect "$MINISHOP_ID" "$BACKEND_ID" | jq -e 'all(.[]; .State.Health.Status=="healthy")' >/dev/null
}
for attempt in {1..60}; do
  if guard_ready=$(docker inspect -f '{{.State.Health.Status}}' "$BACKEND_ID") && [[ $guard_ready == healthy ]]; then break; fi
  sleep 2
done
guard
started=$(docker inspect -f '{{.State.StartedAt}}' "$BACKEND_ID")
shop=$(docker inspect -f '{{.State.StartedAt}}' "$MINISHOP_ID")
timeout 2420 docker exec -i "$BACKEND_ID" python -uB - "$RESOURCE_ID" "$MINISHOP_ID" "$BACKEND_ID" "$started" off 2400 \
  < "$(dirname "$0")/../../tests/controlled_recovery/readiness.py"
guard
test "$started" = "$(docker inspect -f '{{.State.StartedAt}}' "$BACKEND_ID")"
test "$shop" = "$(docker inspect -f '{{.State.StartedAt}}' "$MINISHOP_ID")"
echo "OFF readiness passed"

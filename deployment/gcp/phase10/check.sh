#!/usr/bin/env bash
set -euo pipefail
[[ $PWD == /tmp/phase10-prep-* ]]
root="$HOME/projects/aiops-validation-74cced5"
src="$root/source"
net="candidate-$(basename "$PWD")-$$"
image=aiops-phase10-backend:09449d2174ff
loki=grafana/loki@sha256:4c86f2ad5003304c8da84d29da2279b04eb999d716f8089c88e4fa4a44b0781e
alloy=grafana/alloy@sha256:74a1164f67d9ca7aa08e2d83cbe757bfcc1347376f89b90ac41ab1b668881ee9
mkdir -p fixtures
cp "$src/monitoring/remediation-broker/broker.py" "$src/monitoring/docker-stats/transport.py" coexist.py fixtures/
chmod 755 fixtures
chmod 644 fixtures/*.py
config() {
  sudo env POSTGRES_USER=candidate POSTGRES_DB=candidate POSTGRES_PASSWORD="$(openssl rand -hex 16)" \
    SECRET_KEY="$(openssl rand -hex 32)" GCP_MINISHOP_SECRET_FILE=/dev/null GCP_GEMINI_KEY_FILE=/dev/null \
    GCP_INSIGHT_PROVIDER=gemini GCP_GEMINI_MODEL=gemini-3.1-flash-lite GCP_LOG_SEARCH_ENABLED=true \
    GCP_BACKEND_LOG_STREAM="$(openssl rand -hex 16)" GCP_MINISHOP_LOG_STREAM="$(openssl rand -hex 16)" \
    GCP_LOKI_IMAGE="$loki" GCP_ALLOY_IMAGE="$alloy" GCP_LOG_BINDING_FILE=/dev/null \
    GCP_REMEDIATION_TOKEN_FILE=/dev/null GCP_REMEDIATION_BINDING_FILE=/dev/null \
    GCP_REMEDIATION_RESOURCE_ID="$(cat /proc/sys/kernel/random/uuid)" GCP_REMEDIATION_RUNTIME_ID="$(openssl rand -hex 32)" \
    GCP_REMEDIATION_READONLY_ENABLED=true GCP_REMEDIATION_EMERGENCY_DISABLED=false \
    docker compose --env-file /dev/null --project-directory "$src" -p "$net" \
    -f "$PWD/compose.gcp.yml" -f "$src/compose.gcp-http.yml" -f "$root/phase7e/compose.candidate.yml" \
    -f "$root/phase7f/broker.yml" -f "$root/phase8e-final/monitor.yml" -f "$PWD/compose.gcp-gemini.yml" \
    -f "$src/compose.gcp-logging.yml" -f "$root/phase8e-final/nocopy.yml" \
    -f "$src/compose.gcp-remediation-readonly.yml" -f "$root/phase8e-final/broker.yml" \
    -f "$PWD/images.yml" config --format json
}
resolved=$(config)
jq -e '.services | length == 11 and .backend.image=="aiops-phase10-backend:09449d2174ff"
  and .frontend.image=="aiops-phase10-frontend:09449d2174ff"
  and all(.backend.volumes[]; .target!="/app/app/core/config.py")
  and (.backend.environment | .ML_MONITOR_ENABLED=="false" and .ML_MONITOR_RESOURCE_ID==""
  and .AUTO_DETECTOR_ENABLED=="true" and .PREDICTIVE_MONITOR_ENABLED=="true"
  and .INSIGHT_TIMEOUT_SECONDS=="15" and .LOG_SEARCH_ENABLED=="true" and .REMEDIATION_READONLY_ENABLED=="true")' <<< "$resolved"
jq '.services | {MiB:([.[].mem_limit]|map(tonumber)|add/1048576),cpu:([.[].cpus]|map(tonumber)|add)}' <<< "$resolved"
sudo docker network create --internal "$net" >/dev/null
ids=()
cleanup() {
  for id in "${ids[@]}"; do sudo docker rm -fv "$id" >/dev/null; done
  sudo docker network rm "$net" >/dev/null
}
trap cleanup EXIT
base=(sudo docker run --pull never --network "$net" --pids-limit 96)
pg=$("${base[@]}" -d --network-alias db --memory 256m --memory-swap 256m --cpus .5 \
  --tmpfs /var/lib/postgresql/data:rw,size=128m -e POSTGRES_USER=candidate -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17.5-alpine3.21)
ids+=("$pg")
log=$("${base[@]}" -d --network-alias loki --memory 384m --memory-swap 384m --cpus .35 \
  --user 10001:10001 --tmpfs /loki:rw,size=128m,uid=10001,gid=10001 \
  -v "$src/monitoring/logging/loki.gcp.yml:/etc/loki/config.yml:ro" "$loki" -config.file=/etc/loki/config.yml)
ids+=("$log")
for i in {1..30}; do
  if sudo docker exec "$pg" pg_isready -h 127.0.0.1 -U candidate >/dev/null; then break; fi
  sleep 1
done
run=("${base[@]}" --rm --read-only --memory 512m --memory-swap 512m --cpus 1 --cap-drop ALL \
  --tmpfs /tmp:rw,mode=1777,size=32m -e ENVIRONMENT=test -e DATABASE_URL=postgresql+psycopg://candidate@db/candidate \
  -e PYTHONPATH=/app:/fixtures -v "$PWD/fixtures:/fixtures:ro" -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1)
"${run[@]}" --entrypoint alembic mca-major-project-1-backend:validation-74cced5 upgrade head
"${run[@]}" --entrypoint alembic "$image" current | grep '20261206_0008 (head)'
jq -r '.services.backend.environment | to_entries[] | select(.key|test("^(AUTO_DETECTOR_ENABLED|PREDICTIVE_MONITOR_ENABLED|INSIGHT_PROVIDER|INSIGHT_TIMEOUT_SECONDS|GEMINI_MODEL|LOG_SEARCH_ENABLED|LOG_STREAM_ID|LOG_SOURCE_STREAMS|LOG_READER_MODE|LOKI_URL|REMEDIATION_READONLY_ENABLED|REMEDIATION_EMERGENCY_DISABLED|REMEDIATION_BROKER_URL)$")) | "\(.key)=\(.value)"' <<< "$resolved" |
  "${run[@]}" --env-file /dev/stdin -e ML_MONITOR_ENABLED=true --entrypoint python "$image" /fixtures/coexist.py

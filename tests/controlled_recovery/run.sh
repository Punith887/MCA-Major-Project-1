#!/usr/bin/env bash
set -euo pipefail
[[ $PWD =~ ^/tmp/phase12-[a-f0-9]{12}$ ]]
net=${PWD##*/}
# Opt-in audience access only on this disposable fixture, never production.
AUDIENCE_DEMO=${AUDIENCE_DEMO:-0}
[[ "$AUDIENCE_DEMO" =~ ^[01]$ ]]
audience=()
if [[ "$AUDIENCE_DEMO" == 1 ]]; then
  [[ ${1:-} == auto13c && ${PAIR_TRIAL:-0} == 0 && -t 0 ]]
  command -v curl >/dev/null
  # Fixed loopback-only shopper port. No API, metrics, database or control ports.
  audience=(--publish 127.0.0.1:18011:8010 -v "$PWD/minishop/static:/app/static:ro")
fi
test ! -e active
umask 077
ids=()
d=(sudo docker)
if [[ "$AUDIENCE_DEMO" == 1 ]]; then
  # The audience variant is for a dedicated disposable Docker daemon only.
  # Existing containers (even stopped) mean this is not a clean validator.
  existing=$("${d[@]}" ps -aq)
  if [[ -n "$existing" ]]; then
    printf 'Refusing audience demo: this Docker host contains existing containers. Use a dedicated isolated validator.\n' >&2
    exit 1
  fi
fi
"${d[@]}" network create --internal "$net" >/dev/null
cleanup(){
  if [[ -f active ]]; then unlink active; fi
  for id in "${ids[@]}"; do "${d[@]}" rm -fv "$id" >/dev/null; done
  "${d[@]}" network rm "$net" >/dev/null
}
trap cleanup EXIT
base=(sudo docker run --network "$net" --pull never --pids-limit 96 --cap-drop ALL --security-opt no-new-privileges --read-only)
image=aiops-phase11-backend:ea6c68b
if [[ ${PAIR_TRIAL:-0} == 1 ]]; then
  [[ ${1:-} == auto13c ]]
  image=aiops-phase14-backend:80fbd55
fi
front=aiops-phase11-frontend:ea6c68b
b=(); f=()
for p in backend/app/*/*.py backend/app/api/routes/*.py backend/alembic/versions/*.py; do [[ -f $p ]] || continue; b+=(-v "$PWD/$p:/app/${p#backend/}:ro"); done
for p in frontend/src/*/*; do f+=(-v "$PWD/$p:/app/${p#frontend/}:ro"); done
client=("${base[@]}" --rm --memory 512m --memory-swap 512m --cpus 1 --tmpfs /tmp:rw,size=64m,mode=1777)
py=("${client[@]}" "${b[@]}" -e ENVIRONMENT=test -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/app:/checks
    -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 --entrypoint sh)
if [[ ${1:-all} != live && ${1:-} != auto* ]]; then
 "${py[@]}" -v "$PWD/backend/tests:/checks:ro" "$image" -ec 'python -m pytest -q --tb=short -p no:cacheprovider /checks/test_recovery.py /checks/test_remediation.py; cat /sys/fs/cgroup/memory.peak'
 "${client[@]}" "${f[@]}" --tmpfs /app/node_modules/.vite:rw,size=16m,mode=1777 --tmpfs /app/node_modules/.vite-temp:rw,size=16m,mode=1777 --entrypoint sh "$front" -ec 'node_modules/.bin/vitest run src/tests/AutonomousOperationsPage.test.tsx --maxWorkers=1 --minWorkers=1; cat /sys/fs/cgroup/memory.peak'
fi
[[ ${1:-all} != tests ]] || exit 0
mkdir control socket fixtures
touch active control/STOP
openssl rand -hex 32 >fixtures/key
rid=$(cat /proc/sys/kernel/random/uuid)
project=$(cat /proc/sys/kernel/random/uuid)
demo=(-e MINISHOP_DEMO_ENABLED=false)
extra=()
scrape=3
if [[ ${1:-} == auto13c ]]; then
  scrape=15
  openssl rand -hex 32 >fixtures/demo
  sudo chown 10001:19013 fixtures/demo
  sudo chmod 440 fixtures/demo
  chmod 755 fixtures
  mkdir demo-socket
  sudo chown 10001:19013 demo-socket
  sudo chmod 2710 demo-socket
  demo=(-v "$PWD/minishop/app.py:/app/app.py:ro" -v "$PWD/minishop/run.py:/app/run.py:ro"
        -v "$PWD/fixtures/demo:/run/secrets/minishop_demo:ro" -e MINISHOP_SUSTAINED_DEMO_ENABLED=true
        -e MINISHOP_DEMO_ENABLED=true -e MINISHOP_DEMO_SOCKET_ENABLED=true -e MINISHOP_DEMO_SOCKET_GID=19013
        -v "$PWD/demo-socket:/run/minishop-demo")
  extra=(--group-add 19013 -v "$PWD/demo-socket:/run/minishop-demo:ro")
  unlink control/STOP
elif [[ ${1:-} == auto* ]]; then
  openssl rand -hex 32 >fixtures/demo
  sudo chown 10001:10001 fixtures/demo
  # Disposable fixture permits repeated controlled probes within one minute.
  sed 's/deadline = next_activation = now + 60/deadline = now + 60/' minishop/app.py >fixture.py
  chmod 644 fixture.py
  chmod 755 fixtures control
  mkdir demo-socket
  sudo chown 10001:10001 demo-socket
  demo=(-v "$PWD/fixture.py:/app/app.py:ro" -v "$PWD/fixtures/demo:/run/secrets/minishop_demo:ro"
        -e MINISHOP_DEMO_ENABLED=true -e MINISHOP_DEMO_SOCKET_ENABLED=true -v "$PWD/demo-socket:/run/minishop-demo")
  unlink control/STOP
  exercise_mount="$PWD/demo-socket"
fi
shop=$("${base[@]}" -d --network-alias minishop --memory 192m --cpus .4 --tmpfs /tmp:rw,size=8m,mode=1777 \
 --label "com.docker.compose.project=$net" --label com.docker.compose.service=minishop \
 "${demo[@]}" "${audience[@]}" -e MINISHOP_CHECKOUT_DEMO_ENABLED=false mca-major-project-1-minishop:validation-74cced5)
ids+=("$shop")
if [[ "$AUDIENCE_DEMO" == 1 ]]; then
  [[ $("${d[@]}" port "$shop" 8010/tcp) == "127.0.0.1:18011" ]]
  [[ $("${d[@]}" network inspect "$net" --format '{{.Internal}}') == true ]]
  health=""
  for i in {1..30}; do
    if health=$(curl --noproxy '*' --fail --silent --max-time 2 http://127.0.0.1:18011/health) && [[ "$health" == '{"status":"ok"}' ]]; then break; fi
    sleep 1
  done
  [[ "$health" == '{"status":"ok"}' ]]
  # Abort before any fault if the controller accidentally shares the shopper listener.
  [[ $(curl --noproxy '*' --silent --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:18011/demo/status) == 404 ]]
  printf '\nIsolated MiniShop (NO public site): http://127.0.0.1:18011/\n'
fi
jq -n --arg r "$rid" --arg p "$project" --arg id "$shop" --arg n "$net" '{service:"minishop",compose_project:$n,runtime_id:$id,project_id:$p,resource_id:$r}' >fixtures/binding
cat >prom.yml <<EOF
global:
  scrape_interval: ${scrape}s
  scrape_timeout: 2s
scrape_configs:
  - job_name: minishop
    static_configs:
      - targets: ["minishop:9100"]
EOF
chmod 644 prom.yml fixtures/binding
sudo chown 10001:10001 fixtures/key
chmod 755 tests tests/controlled_recovery monitoring monitoring/remediation-broker monitoring/docker-stats
chmod 755 fixtures socket
sudo chmod 755 control
sudo chown 10001:10001 control
prom=$("${base[@]}" -d --network-alias prometheus --memory 256m --cpus .35 --tmpfs /prometheus:rw,size=64m,uid=65534,gid=65534 -v "$PWD/prom.yml:/etc/prometheus/prometheus.yml:ro" prom/prometheus:v3.5.0)
ids+=("$prom")
pg=$(sudo docker run -d --network "$net" --pull never --network-alias db --memory 256m --cpus .5 --tmpfs /var/lib/postgresql/data:rw,size=96m -e POSTGRES_USER=test -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17.5-alpine3.21)
ids+=("$pg")
for i in {1..30}; do if sudo docker exec "$pg" pg_isready -h 127.0.0.1 -U test >/dev/null; then break; fi; sleep 1; done
py+=(-e DATABASE_URL=postgresql+psycopg://test@db/test)
"${py[@]}" "$image" -ec 'alembic upgrade head; alembic current' 2>migration.log
sudo env PYTHONPATH="$PWD/monitoring/docker-stats" timeout 420 python3 -B tests/controlled_recovery/relay.py "$shop" "$net" >relay.log 2>&1 &
for i in {1..10}; do if [[ -S socket/docker.sock ]]; then break; fi; sleep 1; done
test -S socket/docker.sock
broker=$("${base[@]}" -d --network-alias restart-broker --memory 64m --cpus .2 --user 10001:10001 \
 --tmpfs /var/lib/restart:rw,size=4m,uid=10001,gid=10001 -v "$PWD/socket:/run/restart:ro" \
 -v "$PWD/fixtures/key:/run/secrets/restart_token:ro" -v "$PWD/fixtures/binding:/run/secrets/remediation_binding:ro" \
 -v "$PWD/control:/run/restart-control:ro" -v "$PWD/monitoring/remediation-broker:/broker:ro" \
 -e PYTHONPATH=/transport -v "$PWD/monitoring/docker-stats:/transport:ro" -e ALLOW_MINISHOP_RESTART=true \
 -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python "$image" /broker/restart.py)
ids+=("$broker")
sleep 2
sudo docker logs "$broker"
if [[ "$AUDIENCE_DEMO" == 1 ]]; then
  printf 'Open the isolated shop in your browser. Choose a product and be ready to check out.\n'
  printf 'The audience window runs automatically: baseline, Manual DevOps fault, then Intelligent AIOps recovery.\n'
  read -r -t 60 -p 'Press Enter when ready (60 seconds maximum): ' _
fi
"${py[@]}" -v "$PWD/fixtures:/fixtures:ro" --user 10001:10001 -v "${exercise_mount:-$PWD/control}:/control" -v "$PWD/tests/controlled_recovery:/exercise:ro" \
 -e PROMETHEUS_URL=http://prometheus:9090 -e REMEDIATION_READONLY_ENABLED=true -e REMEDIATION_RESTART_ENABLED=true \
 -e REMEDIATION_RESTART_TOKEN_FILE=/fixtures/key -e REMEDIATION_RESOURCE_ID="$rid" -e REMEDIATION_RUNTIME_ID="$shop" \
 "${extra[@]}" -e PAIR_TRIAL="${PAIR_TRIAL:-0}" -e AUDIENCE_DEMO="$AUDIENCE_DEMO" -e SCENARIO="${1:-all}" "$image" -ec 'if [ "$SCENARIO" = auto13c ]; then python -u /exercise/sustained.py; elif echo "$SCENARIO" | grep -q "^auto"; then python -u /exercise/autonomous.py; else python -u /exercise/exercise.py; fi; cat /sys/fs/cgroup/memory.peak'
cat relay.log
test "$(grep -cx 'isolated restart status 204' relay.log)" = 1
for id in "$broker" "$shop"; do sudo docker exec "$id" cat /sys/fs/cgroup/memory.peak; done

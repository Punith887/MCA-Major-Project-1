#!/usr/bin/env bash
# Dedicated, disposable GCP test VM only. Never run this on production.
set -Eeuo pipefail
trap 'echo "Demo setup stopped at line $LINENO. No further actions will be taken." >&2' ERR
[[ -t 0 ]]
repo=$(git rev-parse --show-toplevel)
expected=${EXPECTED_GCP_PROJECT:?Set the separately provisioned test project ID}
[[ "$expected" =~ ^aiops-demo-test-[a-f0-9]{8}$ ]]
actual=$(curl --noproxy '*' -fsS --max-time 3 -H 'Metadata-Flavor: Google' \
  http://metadata.google.internal/computeMetadata/v1/project/project-id)
[[ "$actual" == "$expected" && "$(hostname -s)" == aiops-demo-test-01 ]] || { echo 'Wrong VM. STOP.' >&2; exit 1; }
d=(sudo docker --host unix:///var/run/docker.sock)
existing=$("${d[@]}" ps -aq)
[[ -z "$existing" ]] || { echo 'Occupied Docker daemon: STOP. No containers modified.' >&2; exit 1; }
for image in aiops-demo-backend:isolated aiops-demo-frontend:isolated aiops-demo-minishop:isolated postgres:17.5-alpine3.21 prom/prometheus:v3.5.0; do
  "${d[@]}" image inspect "$image" >/dev/null
done
for binary in ss jq openssl python3 timeout; do command -v "$binary" >/dev/null; done
frontend_api=$("${d[@]}" image inspect aiops-demo-frontend:isolated --format '{{range .Config.Env}}{{println .}}{{end}}' | awk '/^VITE_API_BASE_URL=/{print}')
[[ "$frontend_api" == "VITE_API_BASE_URL=http://127.0.0.1:18000/api" ]] || { echo 'Wrong isolated frontend API address. Rebuild only the test frontend with the required VITE_API_BASE_URL.' >&2; exit 1; }
for port in 15173 18000 18011; do
  listeners=$(ss -ltnH "sport = :$port")
  if [[ -n "$listeners" ]]; then echo "Occupied port $port; STOP."; exit 1; fi
done
umask 077
work=/tmp/phase12-$(openssl rand -hex 6)
mkdir -m 700 "$work"
cd "$work"
net=$(basename "$work")
ids=()
backend="" observer="" shop="" broker="" pg="" access_pid=""
mkdir control socket fixtures demo-socket stats-socket
touch active control/STOP
chmod 755 fixtures socket
sudo chown 10001:19013 demo-socket
sudo chmod 2710 demo-socket
sudo chown 10001:10001 control stats-socket
sudo chmod 755 control
sudo chmod 770 stats-socket
openssl rand -hex 32 >fixtures/key
openssl rand -hex 32 >fixtures/demo
sudo chown 10001:10001 fixtures/key
sudo chmod 400 fixtures/key
sudo chown 10001:19013 fixtures/demo
sudo chmod 440 fixtures/demo
rid=$(cat /proc/sys/kernel/random/uuid)
project=$(cat /proc/sys/kernel/random/uuid)
dbpass=$(openssl rand -hex 24)
loginpass=$(openssl rand -hex 20)
appsecret=$(openssl rand -hex 32)
"${d[@]}" network create --internal "$net" >/dev/null
cleanup(){
  set +e
  if [[ -n "$access_pid" ]]; then kill "$access_pid" 2>/dev/null || true; wait "$access_pid" 2>/dev/null || true; fi
  sudo touch "$work/control/STOP"
  [[ ! -e "$work/active" ]] || rm -f "$work/active"
  if [[ -n "$pg" ]]; then
    "${d[@]}" exec "$pg" psql -U test -d test -At -c "SELECT json_build_object('id',id,'action',action,'resource_id',resource_id,'created_at',created_at)::text FROM audit_logs ORDER BY id;" >"$work/audit.jsonl" 2>"$work/audit.err"
    "${d[@]}" exec "$pg" psql -U test -d test -At -c "SELECT json_build_object('id',id,'state',state,'mode',mode,'health',health,'started_at',started_at,'finished_at',finished_at)::text FROM remediation_executions ORDER BY started_at;" >"$work/execution.jsonl" 2>"$work/execution.err"
  fi
  for item in "backend:$backend" "observer:$observer" "minishop:$shop" "broker:$broker"; do
    name=${item%%:*}; id=${item#*:}
    [[ -z "$id" ]] || "${d[@]}" logs "$id" >"$work/$name.log" 2>&1
  done
  local failed=0
  for ((i=${#ids[@]}-1; i>=0; i--)); do "${d[@]}" rm -fv "${ids[i]}" >/dev/null 2>&1 || failed=1; done
  "${d[@]}" network rm "$net" >/dev/null 2>&1 || failed=1
  if [[ $failed == 0 ]]; then echo "Isolated containers and network removed; evidence directory: $work"
  else echo "WARNING: cleanup incomplete. Inspect only test VM containers; evidence directory: $work" >&2; fi
  echo 'Do not share backend.env, fixture credentials, or the temporary login password.'
}
trap cleanup EXIT
trap 'exit 130' INT TERM
base=("${d[@]}" run -d --network "$net" --pull never --pids-limit 128 --cap-drop ALL --security-opt no-new-privileges)
readbase=("${base[@]}" --read-only --tmpfs /tmp:rw,size=64m,mode=1777)
labels=(--label "com.docker.compose.project=$net")
shop=$("${readbase[@]}" --name "$net-shop" --network-alias minishop "${labels[@]}" --label com.docker.compose.service=minishop \
  --memory 256m \
  -e ENVIRONMENT=test -e MINISHOP_DEMO_ENABLED=true -e MINISHOP_SUSTAINED_DEMO_ENABLED=true \
  -e MINISHOP_DEMO_SOCKET_ENABLED=true -e MINISHOP_DEMO_SOCKET_GID=19013 -e MINISHOP_CHECKOUT_DEMO_ENABLED=false \
  -v "$work/demo-socket:/run/minishop-demo" -v "$work/fixtures/demo:/run/secrets/minishop_demo:ro" aiops-demo-minishop:isolated)
ids+=("$shop")
jq -n --arg p "$project" --arg r "$rid" --arg id "$shop" --arg n "$net" \
  '{service:"minishop",compose_project:$n,runtime_id:$id,project_id:$p,resource_id:$r}' >fixtures/binding
chmod 644 fixtures/binding
pg=$("${d[@]}" run -d --network "$net" --pull never --name "$net-db" --network-alias db \
  "${labels[@]}" --label com.docker.compose.service=postgres --memory 512m \
  --tmpfs /var/lib/postgresql/data:rw,size=256m -e POSTGRES_USER=test -e POSTGRES_DB=test \
  -e POSTGRES_PASSWORD="$dbpass" postgres:17.5-alpine3.21)
ids+=("$pg")
ready=0
for i in {1..40}; do if "${d[@]}" exec "$pg" pg_isready -h 127.0.0.1 -U test -d test >/dev/null; then ready=1; break; fi; sleep 1; done
[[ $ready == 1 ]]
cat >prom.yml <<EOF
global:
  scrape_interval: 15s
  scrape_timeout: 3s
scrape_configs:
  - job_name: minishop
    static_configs:
      - targets: ["minishop:9100"]
  - job_name: aiops-backend
    static_configs:
      - targets: ["backend:8000"]
  - job_name: docker-containers
    static_configs:
      - targets: ["stats-collector:9108"]
    # Translate only the fixture project label. IDs and telemetry are real.
    metric_relabel_configs:
      - source_labels: [project]
        regex: "$net"
        target_label: project
        replacement: "mca-major-project-1"
EOF
chmod 644 prom.yml
prom=$("${base[@]}" --read-only --name "$net-prom" --network-alias prometheus "${labels[@]}" \
  --label com.docker.compose.service=prometheus --memory 512m --tmpfs /prometheus:rw,size=128m,uid=65534,gid=65534 \
  -v "$work/prom.yml:/etc/prometheus/prometheus.yml:ro" prom/prometheus:v3.5.0)
ids+=("$prom")
# Existing reduced-data broker; only this dedicated daemon and namespace.
sockgid=$(stat -c '%g' /var/run/docker.sock)
stats_broker=$("${d[@]}" run -d --network none --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  --name "$net-stats-broker" --user 10001:10001 --group-add "$sockgid" --memory 128m --pids-limit 64 \
  -e COMPOSE_SCOPE="$net" -v /var/run/docker.sock:/var/run/docker.sock:ro -v "$work/stats-socket:/run/broker" \
  -v "$repo/monitoring/docker-stats:/stats:ro" --entrypoint python aiops-demo-backend:isolated -B /stats/broker.py)
ids+=("$stats_broker")
stats=$("${readbase[@]}" --name "$net-stats" --network-alias stats-collector --memory 128m --user 10001:10001 \
  -e METRICS_LISTEN_ADDRESS=0.0.0.0 -v "$work/stats-socket:/run/broker:ro" \
  -v "$repo/monitoring/docker-stats:/stats:ro" --entrypoint python aiops-demo-backend:isolated -B /stats/collector.py)
ids+=("$stats")
# The existing relay forwards at most one restart for the newly created fixture ID.
sudo env PYTHONPATH="$repo/monitoring/docker-stats" timeout 2400 python3 -B \
  "$repo/tests/controlled_recovery/relay.py" "$shop" "$net" >relay.log 2>&1 &
for i in {1..20}; do [[ -S socket/docker.sock ]] && break; sleep 1; done
[[ -S socket/docker.sock ]]
broker=$("${readbase[@]}" --name "$net-restart" --network-alias restart-broker --memory 128m --user 10001:10001 \
  --tmpfs /var/lib/restart:rw,size=8m,uid=10001,gid=10001 \
  -v "$work/socket:/run/restart:ro" -v "$work/fixtures/key:/run/secrets/restart_token:ro" \
  -v "$work/fixtures/binding:/run/secrets/remediation_binding:ro" -v "$work/control:/run/restart-control:ro" \
  -v "$repo/monitoring/remediation-broker:/broker:ro" -v "$repo/monitoring/docker-stats:/transport:ro" \
  -e PYTHONPATH=/transport -e ALLOW_MINISHOP_RESTART=true \
  --entrypoint python aiops-demo-backend:isolated -B /broker/restart.py)
ids+=("$broker")
cat >backend.env <<EOF
ENVIRONMENT=test
DATABASE_URL=postgresql+psycopg://test:$dbpass@db/test
SECRET_KEY=$appsecret
PROMETHEUS_URL=http://prometheus:9090
CORS_ORIGINS=http://127.0.0.1:15173,http://localhost:15173
AUTO_DETECTOR_ENABLED=true
ML_MONITOR_ENABLED=false
PREDICTIVE_MONITOR_ENABLED=false
AUTOMATIC_INVESTIGATION_ENABLED=true
INSIGHT_PROVIDER=deterministic
MINISHOP_DEMO_ENABLED=true
MINISHOP_SUSTAINED_DEMO_ENABLED=true
MINISHOP_DEMO_RESOURCE_ID=$rid
MINISHOP_DEMO_SECRET_FILE=/fixtures/demo
AUTONOMOUS_RECOVERY_ENABLED=true
REMEDIATION_RESOURCE_ID=$rid
REMEDIATION_RUNTIME_ID=$shop
REMEDIATION_READONLY_ENABLED=true
REMEDIATION_RESTART_ENABLED=true
REMEDIATION_RESTART_TOKEN_FILE=/fixtures/key
EOF
"${d[@]}" run --rm --network "$net" --pull never --read-only --tmpfs /tmp:rw,size=64m,mode=1777 \
  --cap-drop ALL --security-opt no-new-privileges --memory 768m \
  --env-file "$work/backend.env" -e DEMO_LOGIN_PASSWORD="$loginpass" \
  -v "$work/fixtures:/fixtures:ro" -v "$repo/tests/controlled_recovery/dashboard_seed.py:/app/demo_seed.py:ro" \
  --entrypoint sh aiops-demo-backend:isolated -ec 'alembic upgrade head; python -B /app/demo_seed.py'
backend=$("${readbase[@]}" --name "$net-backend" --network-alias backend "${labels[@]}" --label com.docker.compose.service=backend \
  --memory 2048m --group-add 19013 \
  --env-file "$work/backend.env" -v "$work/fixtures:/fixtures:ro" -v "$work/demo-socket:/run/minishop-demo:ro" \
  --entrypoint uvicorn aiops-demo-backend:isolated app.main:app --host 0.0.0.0 --port 8000 --workers 1)
ids+=("$backend")
front=$("${base[@]}" --name "$net-front" --network-alias frontend "${labels[@]}" --label com.docker.compose.service=frontend \
  --memory 1024m aiops-demo-frontend:isolated)
ids+=("$front")
# Docker Engine can suppress port publishing on an --internal network.
# Keep it internal: forward only the three fixed app addresses on host loopback.
[[ $("${d[@]}" network inspect "$net" --format '{{.Internal}}') == true ]]
for id in "$shop" "$backend" "$front"; do
  published=$("${d[@]}" port "$id")
  [[ -z "$published" ]] || { echo 'Unexpected Docker published ports; STOP.' >&2; exit 1; }
done
ip_for() { "${d[@]}" inspect --format "{{(index .NetworkSettings.Networks \"$net\").IPAddress}}" "$1"; }
shop_ip=$(ip_for "$shop")
backend_ip=$(ip_for "$backend")
front_ip=$(ip_for "$front")
python3 -B -u - "$front_ip" "$backend_ip" "$shop_ip" >access.log 2>&1 <<'PY_RELAY' &
"""Bounded, loopback-only TCP relay to this run's three internal container IPs."""
import asyncio
import ipaddress
import sys

targets = [(15173, sys.argv[1], 5173), (18000, sys.argv[2], 8000),
           (18011, sys.argv[3], 8010)]
private = tuple(ipaddress.ip_network(net) for net in
                ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
assert len({ip for _, ip, _ in targets}) == 3
for _, ip, _ in targets:
    assert any(ipaddress.IPv4Address(ip) in net for net in private)
active = 0

async def pump(reader, writer):
    while data := await asyncio.wait_for(reader.read(65536), 180):
        writer.write(data)
        await asyncio.wait_for(writer.drain(), 10)
    if writer.can_write_eof():
        writer.write_eof()

async def forward(reader, writer, ip, port):
    global active
    if active >= 48:
        writer.close()
        return
    active += 1
    upstream = None
    tasks = []
    try:
        remote, upstream = await asyncio.wait_for(asyncio.open_connection(ip, port), 4)
        tasks = [asyncio.create_task(pump(reader, upstream)),
                 asyncio.create_task(pump(remote, writer))]
        await asyncio.gather(*tasks)
    except (OSError, TimeoutError, ConnectionError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if upstream is not None:
            upstream.close()
        writer.close()
        active -= 1

async def main():
    servers = []
    try:
        for listen, ip, port in targets:
            server = await asyncio.start_server(
                lambda r, w, ip=ip, port=port: forward(r, w, ip, port),
                "127.0.0.1", listen, limit=65536)
            servers.append(server)
        print("Loopback relay ready")
        await asyncio.sleep(2400)
    finally:
        for server in servers:
            server.close()
        await asyncio.gather(*(server.wait_closed() for server in servers))

asyncio.run(main())
PY_RELAY
access_pid=$!
for i in {1..10}; do
  if grep -qx 'Loopback relay ready' access.log; then break; fi
  kill -0 "$access_pid" 2>/dev/null || { cat access.log >&2; exit 1; }
  sleep 1
done
grep -qx 'Loopback relay ready' access.log
for port in 15173 18000 18011; do
  listeners=$(ss -ltnH "sport = :$port" | awk '{print $4}')
  [[ "$listeners" == "127.0.0.1:$port" ]] || { echo "Unsafe listener on $port; STOP." >&2; exit 1; }
done
echo 'Private loopback relay started. Checking application health and fresh telemetry.'
ready=0
for i in {1..60}; do
  if curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:18011/health >/dev/null &&
     curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:18000/api/health >/dev/null &&
     curl --noproxy '*' --max-time 2 -fsS http://127.0.0.1:15173/ >/dev/null &&
     "${d[@]}" exec "$backend" python -c 'from app.core.config import get_settings; from app.services.prometheus_service import PrometheusClient; s=get_settings(); c=PrometheusClient(s.prometheus_url,timeout_seconds=2); rows=c.query_container_metrics(); assert any(x["service"]=="minishop" and x["container_id"]==s.remediation_runtime_id for x in rows); c.query_minishop_scrape(); c.close()' >/dev/null 2>&1; then ready=1; break; fi
  sleep 3
done
[[ $ready == 1 ]] || { echo 'Readiness failed. No fault or recovery authorization was started.' >&2; exit 1; }
[[ $(curl --noproxy '*' --max-time 2 -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18011/demo/status) == 404 ]]
# Open only after readiness; recovery still needs one explicit disposable-operator grant.
sudo rm "$work/control/STOP"
observer=$("${readbase[@]}" --name "$net-observer" --memory 192m --user 10001:10001 --group-add 19013 \
  -e ENVIRONMENT=test -e MINISHOP_DEMO_SECRET_FILE=/fixtures/demo \
  -v "$work/fixtures/demo:/fixtures/demo:ro" -v "$work/demo-socket:/run/minishop-demo:ro" \
  -v "$repo/tests/controlled_recovery/dashboard_observe.py:/app/demo_observe.py:ro" \
  --entrypoint python aiops-demo-backend:isolated -B /app/demo_observe.py)
ids+=("$observer")
observed=0
for i in {1..15}; do
  [[ $("${d[@]}" inspect "$observer" --format '{{.State.Running}}') == true ]] || { echo 'Checkout observer stopped; no fault started.' >&2; exit 1; }
  if "${d[@]}" logs "$observer" 2>&1 | grep -F '"checkout_ok": true' >/dev/null; then observed=1; break; fi
  sleep 1
done
[[ "$observed" == 1 ]] || { echo 'Latest lookbook checkout baseline not verified; no fault started.' >&2; exit 1; }
echo 'Latest menswear catalogue and synthetic checkout baseline verified.'
# Verify the exact generated password against the real login endpoint through
# the same loopback relay used by the browser. No token or password is logged.
login_status=$(printf '%s' "$loginpass" | python3 -c '
import sys, urllib.request, urllib.parse, urllib.error
password=sys.stdin.read()
data=urllib.parse.urlencode({"username":"demo-operator@example.com","password":password}).encode()
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
request=urllib.request.Request("http://127.0.0.1:18000/api/auth/login",data=data,method="POST",
    headers={"Content-Type":"application/x-www-form-urlencoded"})
try:
    with opener.open(request,timeout=10) as response:
        print(response.status)
except urllib.error.HTTPError as error:
    print(error.code)
')
[[ "$login_status" == 200 ]] || { echo "Isolated login check failed: HTTP $login_status. No fault initiated." >&2; exit 1; }
echo 'Generated isolated credentials and login endpoint verified: HTTP 200.'
printf '\nISOLATED DASHBOARD READY (no production credentials)\nDashboard: http://127.0.0.1:15173\nMiniShop: http://127.0.0.1:18011\nLogin: demo-operator@example.com\nTemporary password: %s\nProject resource: %s\n' "$loginpass" "$rid"
printf 'Keep this terminal open; use your separate private SSH tunnel. Window: 30 minutes maximum.\n'
printf 'Latest production UI safeguards remain unchanged. Use its real mode buttons; use this private terminal for the isolated fault and one-time recovery grant.\n'
printf '1. Select Manual DevOps, wait for Paused, establish HTTP baseline, verify checkout.\n2. Type FAULT here to arm one sustained interruption. Observe checkout error.\n3. Click Intelligent AIOps, then type AUTHORIZE here immediately; the existing worker must detect and recover.\n'
operator_action(){
  "${d[@]}" exec -i "$backend" python -B - "$1" <<'PY_OPERATOR'
import json
import re
import sys
from uuid import UUID
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.models import User, Project, InfrastructureResource
from app.models.user import UserRole
from app.api.routes.demonstration_mode import fault_control, FaultAction
from app.services import autonomous_recovery as policy
from app.services.automatic_detection import latest
from app.services.demonstration_mode import mode_status
from app.services.demonstration_fault import demo_request
from app.services.http_detection_service import CHECKPOINT
from app.services.prometheus_service import PrometheusClient

def require(condition, message):
    if not condition:
        raise SystemExit("REFUSED: " + message)

action = sys.argv[1]
s = get_settings()
binding = json.loads(Path("/fixtures/binding").read_text())
url = urlsplit(s.database_url)
require(s.environment == "test" and url.hostname == "db" and url.path == "/test"
        and re.fullmatch(r"phase12-[a-f0-9]{12}", binding["compose_project"]),
        "Not the disposable database and namespace.")
rid, project = UUID(binding["resource_id"]), UUID(binding["project_id"])
runtime = binding["runtime_id"]
require(re.fullmatch(r"[a-f0-9]{64}", runtime) and
        s.remediation_resource_id == s.minishop_demo_resource_id == rid and
        s.remediation_runtime_id == runtime and binding["service"] == "minishop",
        "Test resource binding is invalid.")
require(s.minishop_demo_enabled and s.minishop_sustained_demo_enabled
        and s.autonomous_recovery_enabled and s.auto_detector_enabled
        and s.remediation_restart_enabled, "Test switches unavailable.")
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == "demo-operator@example.com"))
    p, resource = db.get(Project, project), db.get(InfrastructureResource, rid)
    require(user and user.is_active and user.role == UserRole.DEVOPS_ENGINEER and p
            and p.owner_id == user.id and p.name == "Isolated MiniShop Recovery Demo"
            and resource and resource.project_id == project
            and resource.resource_name == "minishop:" + runtime,
            "Disposable project owner or runtime missing.")
    state = mode_status(db, resource, s.auto_detector_enabled)
    require(not state["configuration_conflict"], "Mode configuration conflict.")
    try:
        if action == "FAULT":
            require(state["requested_mode"] == "manual" and state["effective_state"] == "paused",
                    "Use the Manual DevOps dashboard button and wait for Paused.")
            require(latest(db, rid, [CHECKPOINT]) is not None,
                    "Use the dashboard's Establish baseline / detect manually button first.")
            require(latest(db, rid, ["demo_fault_requested"]) is None,
                    "This disposable run has already attempted a fault; no retry.")
            source = PrometheusClient(s.prometheus_url, timeout_seconds=3)
            try:
                result = fault_control(rid, FaultAction(action="sustain"), user, db, source)
            finally:
                source.close()
            require(result.get("armed") is True, "Fault outcome not confirmed; stop the run.")
            print("FAULT ARMED: real checkout HTTP 500, expiry", result.get("expires_in_seconds"), "seconds.")
            print("Observe the customer error, then click Intelligent AIOps and type AUTHORIZE immediately.")
        elif action == "AUTHORIZE":
            require(state["requested_mode"] == "aiops",
                    "Click the real Intelligent AIOps dashboard button first.")
            grant = policy.status(db, project, s)
            require(grant["available"] and not grant["enabled"] and grant["revision"] == 0,
                    "One-time recovery grant unavailable or already recorded.")
            observed = latest(db, rid, ["demo_fault_observed"])
            require(observed and observed.details.get("action") == "sustain" and observed.details.get("armed"),
                    "No confirmed sustained test fault.")
            status = demo_request(s, "status")
            require(status["armed"] and status["expires_in_seconds"] >= 60,
                    "Fault not armed or too little time remains; do not extend or re-arm.")
            result = policy.configure(db, user, project,
                policy.PolicyWrite(enabled=True, resource_id=rid, expected_revision=0), s)
            require(result["enabled"] is True, "Authorization outcome not confirmed; check Operations.")
            print("ONE AUTOMATIC RESTART AUTHORIZED. No restart was executed by this command.")
            print("The existing detector and recovery policy must now verify three failure intervals.")
        else:
            raise SystemExit("Unknown test operator action.")
    except HTTPException as exc:
        db.rollback()
        raise SystemExit("REFUSED: HTTP " + str(exc.status_code) + " " + str(exc.detail))
PY_OPERATOR
}
deadline=$((SECONDS + 1800))
while (( SECONDS < deadline )); do
  remaining=$((deadline - SECONDS))
  if ! read -r -t "$remaining" -p 'Type FAULT / AUTHORIZE / STOP (or Ctrl+C to stop): ' action; then break; fi
  case "$action" in
    "") echo "Session remains running. Type STOP to finish." ;;
    STOP) break ;;
    FAULT|AUTHORIZE) operator_action "$action" || echo 'Action not confirmed. Read the refusal; do not retry an uncertain fault or restart.' ;;
    *) echo 'Use FAULT, AUTHORIZE or STOP.' ;;
  esac
done


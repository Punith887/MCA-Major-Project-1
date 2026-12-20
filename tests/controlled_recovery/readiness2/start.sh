source readiness2/lib
test "${1:-}" = approved-supervised-window
exec 9>"$p/release.lock"
flock -n 9
check; stopcheck; targets
test ! -e "$w/activated"; test ! -e "$w/start"; test ! -e "$w/used"; test ! -e "$w/close"
test "$(sudo docker inspect -f '{{.State.StartedAt}}' "$runtime")" = "$(cat "$w/before")"
inventory | cmp candidate/deployed -
sha256sum -c backup/pre.sha256
echo $$ >"$w/setup.pid"
echo $(($(date +%s)+1260)) >"$w/prep-limit"
nohup bash readiness2/watch.sh </dev/null >"$w/watch.log" 2>&1 & watch=$!
echo $watch >"$w/watch.pid"
trap 'sudo touch "$stop"; touch "$w/close"' ERR
kill -0 "$watch"
touch "$w/activated"
timeout -k 10 1200 bash readiness2/prepare.sh
test ! -e "$w/close"; kill -0 "$watch"
sudo test -f "$stop"
timeout -k 3 40 bash candidate/stack.sh exec -T backend python -B - <"$w/base.py" >"$w/baseline.log"
tail -1 "$w/baseline.log"
check; targets; kill -0 "$watch"
test ! -e "$w/close"; sudo test -f "$stop"
date +%s >"$w/start"
end=$(($(cat "$w/start")+1200))
echo "$end" >"$w/end.tmp"
mv "$w/end.tmp" "$w/end"
test "$(bash readiness2/query.sh)" = 0
sudo -n python3 -I -B readiness2/relay.py "$end" </dev/null >"$w/relay.log" 2>&1 &
for i in {1..12}; do if test -S "$w/socket/docker.sock"; then break; fi; sleep 1;done
test -S "$w/socket/docker.sock"
on exec -T restart-broker python -B - <<'PY'
from restart import STOP,RestartPolicy,Path
assert STOP.exists() and Path('/run/restart/docker.sock').is_socket() and not Path('/var/run/docker.sock').exists()
p=RestartPolicy()
assert p.enabled and not p.permitted() and p.cooldown==300
PY
test ! -e "$w/close"
sudo unlink "$stop"
on exec -T backend python -B - <<'PY'
from app.core.config import get_settings
from app.services.remediation_executor import BrokerExecutor
from app.services.demonstration_fault import demo_request
import asyncio
s=get_settings()
assert s.minishop_sustained_demo_enabled and s.autonomous_recovery_enabled and not s.remediation_emergency_disabled
assert not demo_request(s,"status")["armed"]
assert asyncio.run(BrokerExecutor(s).identity(s.remediation_runtime_id))>0
print("scoped identity PASS")
PY
old exec -T backend python -uB - "$rid" "$runtime" "$(cat "$w/start")" <"$w/observe.py" >"$w/observe.log" 2>"$w/observe.err" &
echo $! >"$w/observer.pid"
sleep 4
kill -0 "$(cat "$w/observer.pid")"
touch "$w/ready"
date -u; echo READY

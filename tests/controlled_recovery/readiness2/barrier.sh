source readiness2/lib
stage=$1
wait_seconds=1020
if [[ $stage == off ]]; then wait_seconds=2400; fi
check
sudo test -f "$stop"
test ! -e "$w/start"
test ! -S "$w/socket/docker.sock"
test "$(sudo docker inspect -f '{{.State.StartedAt}}' "$runtime")" = "$(cat "$w/before")"
backend=$(old ps -q backend)
test "$(sudo docker inspect -f '{{.Image}}' "$backend")" = "$(head -1 ../candidate/ids)"
started=$(sudo docker inspect -f '{{.State.StartedAt}}' "$backend")
for n in {1..45}; do
 if test "$(sudo docker inspect -f '{{.State.Health.Status}}' "$backend")" = healthy; then break; fi
 sleep 2
done
test "$(sudo docker inspect -f '{{.State.Health.Status}}' "$backend")" = healthy
old exec -T backend python -uB - "$rid" "$runtime" "$backend" "$started" "$stage" "${2:-$wait_seconds}" <readiness_check.py
sudo test -f "$stop"
test "$(old ps -q backend)" = "$backend"
test "$(sudo docker inspect -f '{{.State.Health.Status}}' "$backend")" = healthy
check
for svc in remediation-broker restart-broker; do
 old exec -T "$svc" cat /run/secrets/remediation_binding </dev/null | cmp candidate/broker.json -
done
old exec -T restart-broker python -B - "$stage" <<'PY'
import sqlite3,sys,time,os
from pathlib import Path
assert Path('/run/restart-control/STOP').is_file()
assert not Path('/run/restart/docker.sock').exists() and not Path('/var/run/docker.sock').exists()
assert os.getenv('ALLOW_MINISHOP_RESTART')==('true' if sys.argv[1]=='prepared' else 'false')
assert int(os.getenv('RESTART_COOLDOWN_SECONDS','300'))==300
with sqlite3.connect('file:/var/lib/restart/claims.sqlite?mode=ro',uri=True) as db:
 assert not db.execute("select count(*) from claims where at>=?",(time.time()-3600,)).fetchone()[0]
PY
targets
echo "PASS $stage STOP, no access, runtime, broker bindings, budget"

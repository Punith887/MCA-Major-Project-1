#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
gate() { current="$*"; echo "CHECK $current" >&2; }
current=setup
trap 'echo "FAIL $current line $LINENO" >&2' ERR
root="$HOME/projects/aiops-validation-74cced5"; prep="$root/phase7e"
cd "$root/source"
candidate=(sudo docker compose --env-file "$prep/.env.gcp" -f compose.gcp.yml -f compose.gcp-http.yml -f "$prep/compose.candidate.yml" -f "$here/broker.yml")
rollback=(sudo docker compose --project-directory "$HOME/projects/MCA-Major-Project-1" --env-file "$prep/.env.gcp" -f "$prep/compose.gcp.yml" -f "$prep/compose.gcp-http.yml" -f "$prep/compose.gcp-release-33918e5.yml" -f "$prep/compose.rollback-images.yml" -f "$here/rollback.yml" -f "$here/broker.yml")
out=$(mktemp -d "$root/phase7f-retry-XXXXXXXX")
echo "Evidence $out"
cat > "$out/records.sql" <<'SQL'
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT format('SELECT %L || ''|'' || count(*)::text || ''|'' || coalesce(md5(string_agg(md5(t::text), '''' ORDER BY md5(t::text))), '''') FROM %I.%I t;', tablename, schemaname, tablename) FROM pg_tables WHERE schemaname='public' ORDER BY tablename
\gexec
COMMIT;
SQL
records() { sudo docker exec -i mca-major-project-1-postgres-1 sh -c 'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$out/records.sql"; }
preserved() { sudo docker inspect --format '{{.Id}} {{json .Mounts}}' mca-major-project-1-postgres-1 mca-major-project-1-prometheus-1 mca-major-project-1-node-exporter-1; }
identity() {
 sudo docker inspect -f '{{.Name}} {{.Id}} {{.Image}}' mca-major-project-1-{backend,frontend,minishop,docker-stats-broker,docker-stats-collector,postgres,prometheus,node-exporter}-1 | sort
}
health() {
 gate "$phase $1 running healthy"
 local status attempt
 for attempt in $(seq 1 60); do
  status=$(sudo docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "mca-major-project-1-$1-1") || return 1
  if [[ $status == 'running healthy' ]]; then return 0; fi
  case "$status" in *unhealthy*|exited*|dead*) break;; esac
  sleep 3
 done
 echo "FAIL $current observed $status" >&2
 sudo docker inspect "mca-major-project-1-$1-1" | jq '.[0].State.Health' > "$out/$phase-$1-health.json"
 return 1
}
http() {
 gate "$phase backend database"
 curl -fsS http://127.0.0.1:8000/api/health | jq -e '.status=="ok" and .database=="connected"' >/dev/null
 gate "$phase minishop HTTP"
 curl -fsS http://127.0.0.1:8011/health >/dev/null
 gate "$phase frontend HTTP"
 curl -fsS http://127.0.0.1:5173/ >/dev/null
}
check_stack() {
 for service in docker-stats-broker docker-stats-collector minishop backend; do health "$service"; done
 http
}
gate candidate-config
"${candidate[@]}" config --quiet
gate rollback-config
"${rollback[@]}" config --format json | jq -e '.services.backend.environment | .PREDICTIVE_MONITOR_RESOURCE_ID==null and .REMEDIATION_RESOURCE_ID==null' >/dev/null
phase=baseline
gate runtime-baseline
identity > "$out/initial"
cmp "$here/baseline" "$out/initial"
check_stack
gate records-before
records > "$out/records-before.txt"
gate mounts-before
preserved > "$out/preserved-before.txt"
gate rollback-images
images=$(grep -o 'sha256:[a-f0-9]*' "$prep/compose.rollback-images.yml")
for id in $images; do gate "rollback image $id"; sudo docker image inspect "$id" >/dev/null; done
if [[ ${1:-} != --deploy ]]; then echo 'PASS preflight only'; exit 0; fi
failure() {
 trap 'echo "FAIL rollback $current line $LINENO" >&2; exit 1' ERR
 echo "FAIL $current line $1" >&2
 phase=rollback
 gate restore-images
 "${rollback[@]}" up -d --no-build --pull never --no-deps docker-stats-broker docker-stats-collector minishop backend frontend > "$out/rollback.log" 2>&1
 check_stack
 gate rollback-records
 records | cmp "$out/records-before.txt" -
 gate rollback-mounts
 preserved | cmp "$out/preserved-before.txt" -
 gate rollback-identities
 identity > "$out/rollback"
 awk '{print $1,$3}' "$out/initial" > "$out/original-images"
 awk '{print $1,$3}' "$out/rollback" | cmp "$out/original-images" -
 cp "$out/rollback" "$here/baseline.tmp"
 mv "$here/baseline.tmp" "$here/baseline"
 echo 'PASS rollback'
 exit 1
}
phase=candidate
trap 'if (( BASH_SUBSHELL )); then exit 1; fi; failure "$LINENO"' ERR
gate deploy-stats
"${candidate[@]}" up -d --no-build --pull never --no-deps docker-stats-broker docker-stats-collector > "$out/stage-stats.log" 2>&1
health docker-stats-broker
health docker-stats-collector
echo 'PASS Docker Stats broker/collector stage'
gate deploy-minishop
"${candidate[@]}" up -d --no-build --pull never --no-deps minishop > "$out/stage-minishop.log" 2>&1
health minishop
gate minishop-http
curl -fsS http://127.0.0.1:8011/health >/dev/null
echo 'PASS MiniShop stage'
gate deploy-backend
"${candidate[@]}" up -d --no-build --pull never --no-deps backend > "$out/stage-backend.log" 2>&1
health backend
gate backend-database
curl -fsS http://127.0.0.1:8000/api/health | jq -e '.status=="ok" and .database=="connected"' >/dev/null
echo 'PASS backend stage; database connected'
gate deploy-frontend
"${candidate[@]}" up -d --no-build --pull never --no-deps frontend > "$out/stage-frontend.log" 2>&1
gate frontend-http
ok=0
for attempt in $(seq 1 30); do if curl -fsS http://127.0.0.1:5173/ > "$out/frontend.html" 2>/dev/null; then ok=1; break; fi; sleep 2; done
test "$ok" = 1
gate frontend-script
grep -q '<script' "$out/frontend.html"
echo 'PASS frontend stage'
gate prometheus-five-targets
ok=0
for attempt in $(seq 1 30); do
 if sudo docker exec mca-major-project-1-prometheus-1 wget -qO- http://localhost:9090/api/v1/targets > "$out/prometheus-targets.json" &&
 jq -e '.status=="success" and (.data.activeTargets|length)==5 and all(.data.activeTargets[]; .health=="up" and .lastError=="")' "$out/prometheus-targets.json" >/dev/null; then ok=1; break; fi
 sleep 3
done
test "$ok" = 1
gate records-after
records > "$out/records-after.txt"
gate record-integrity
diff -u "$out/records-before.txt" "$out/records-after.txt" > "$out/records.diff"
gate mounts-after
preserved > "$out/preserved-after.txt"
gate mount-integrity
cmp -s "$out/preserved-before.txt" "$out/preserved-after.txt"
gate schema-revision
test "$(sudo docker exec mca-major-project-1-postgres-1 sh -c 'psql -XqAt -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version_num FROM alembic_version"')" = 20261206_0008
for service in docker-stats-broker docker-stats-collector minishop backend frontend; do
 name="mca-major-project-1-$service-1"
gate "$service runtime"
 id=$(sudo docker inspect --format '{{.Id}}' "$name")
 old=$(awk -v n="/$name" '$1==n {print $2}' "$out/initial")
 gate "$service fresh runtime"
 [[ $old =~ ^[a-f0-9]{64}$ && $id =~ ^[a-f0-9]{64}$ ]]
 test "$id" != "$old"
 image_service="$service"; case "$service" in docker-stats-*) image_service=docker-stats;; esac
 gate "$service candidate image"
 expected=$(awk -v tag="mca-major-project-1-$image_service:validation-74cced5" '$1==tag {print $2}' "$prep/validation-evidence/image-manifest.txt")
 test "$(sudo docker inspect --format '{{.Image}}' "$name")" = "$expected"
 printf '%s %s\n' "$service" "$id" >> "$out/new-runtime-ids.txt"
done
gate backend-policy
sudo docker inspect mca-major-project-1-backend-1 | jq -e '.[0].Config.Env|map(split("=")|{key:.[0],value:(.[1:]|join("="))})|from_entries|
.AUTO_DETECTOR_ENABLED=="false" and .PREDICTIVE_MONITOR_ENABLED=="false" and .INSIGHT_PROVIDER=="deterministic" and .GEMINI_API_KEY=="" and .GEMINI_API_KEY_FILE=="" and .LOG_SEARCH_ENABLED=="false" and .REMEDIATION_READONLY_ENABLED=="false" and .REMEDIATION_EMERGENCY_DISABLED=="true" and .MINISHOP_DEMO_ENABLED=="false" and .MINISHOP_DEMO_EMERGENCY_DISABLED=="true"' >/dev/null
gate minishop-policy
sudo docker inspect mca-major-project-1-minishop-1 | jq -e '.[0].Config.Env|map(split("=")|{key:.[0],value:(.[1:]|join("="))})|from_entries|
.MINISHOP_DEMO_ENABLED=="false" and .MINISHOP_DEMO_SOCKET_ENABLED=="false" and .MINISHOP_CHECKOUT_DEMO_ENABLED=="false" and .LOG_FILE==""' >/dev/null
for service in docker-stats-broker docker-stats-collector minishop backend; do health "$service"; done
http
for id in $images; do gate "retained $id"; sudo docker image inspect "$id" >/dev/null; done
trap - ERR
echo 'PASS five targets; record counts/content unchanged; schema unchanged; persistent services/mounts unchanged; optional features disabled; rollback images retained'
cat "$out/new-runtime-ids.txt"
echo "PASS deployment complete; evidence: $out"

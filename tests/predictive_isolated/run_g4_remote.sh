#!/bin/sh
# Run from the isolated upload directory only. No production mounts/credentials.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
case "$ROOT" in /tmp/aiops-g4.*) ;; *) exit 2;; esac
NET=aiops-g4-validation
PG=aiops-g4-postgres
BACKEND=mca-major-project-1-backend:gcp-linux-v1
docker image inspect "$BACKEND" postgres:17.5-alpine3.21 >/dev/null
# Refuse to touch preexisting resources with these names.
if docker network inspect "$NET" >/dev/null 2>&1 || docker container inspect "$PG" >/dev/null 2>&1; then
  echo 'Test resource name already exists; refusing reuse.' >&2
  exit 2
fi
made_net=0
made_pg=0
cleanup() {
  if [ "$made_pg" = 1 ]; then docker rm -fv "$PG" >/dev/null; fi
  if [ "$made_net" = 1 ]; then docker network rm "$NET" >/dev/null; fi
}
trap cleanup EXIT
docker network create --internal "$NET" >/dev/null
made_net=1
docker run -d --pull=never --name "$PG" --network "$NET" --network-alias g4-postgres \
  --cpus 0.5 --memory 256m --pids-limit 128 \
  -e POSTGRES_USER=g4_test -e POSTGRES_DB=g4_tests -e POSTGRES_HOST_AUTH_METHOD=trust \
  -e PGDATA=/g4data postgres:17.5-alpine3.21 >/dev/null
made_pg=1
ready() {
  count=0
  until docker exec "$PG" pg_isready -U g4_test -d g4_tests >/dev/null 2>&1; do
    count=$((count+1)); [ "$count" -lt 30 ] || return 1; sleep 1
  done
}
run() {
  executable=$1
  shift
  docker run --rm --pull=never --network "$NET" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --cpus 1 --memory 512m --pids-limit 64 \
    --tmpfs /tmp:rw,nosuid,nodev,size=64m,mode=1777 \
    --mount type=bind,src="$ROOT",dst=/tests,readonly \
    --mount type=bind,src="$ROOT/operator_cli.py",dst=/app/app/operator_cli.py,readonly \
    -e PYTHONPATH=/app:/tests -e PYTHONDONTWRITEBYTECODE=1 \
    -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 -e ENVIRONMENT=test \
    -e DATABASE_URL=postgresql+psycopg://g4_test@g4-postgres/g4_tests \
    -e G4_DATABASE_URL=postgresql+psycopg://g4_test@g4-postgres/g4_tests \
    --entrypoint "$executable" "$BACKEND" "$@"
}
ready
run alembic upgrade head
run alembic current
run python -m unittest discover -s /tests -p test_postgres.py -v
run python /tests/test_postgres.py seed-restart
docker restart "$PG" >/dev/null
ready
run python /tests/test_postgres.py verify-restart

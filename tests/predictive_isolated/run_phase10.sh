#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ "$PWD" == /tmp/phase10-*/tests/predictive_isolated ]] || exit 2
root=$(cd ../.. && pwd)
net=$(basename "$root")
pg=
cleanup() {
  if [[ -n "$pg" ]]; then sudo docker rm -fv "$pg" >/dev/null; fi
  sudo docker network rm "$net" >/dev/null
}
sudo docker network create --internal "$net" >/dev/null
trap cleanup EXIT
pg=$(sudo docker run --pull never -d --network "$net" --network-alias g4-postgres \
  --memory 256m --memory-swap 256m --cpus .5 --pids-limit 96 \
  --tmpfs /var/lib/postgresql/data:rw,size=128m \
  -e POSTGRES_DB=g4_tests -e POSTGRES_USER=g4_test -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17.5-alpine3.21)
for i in {1..40}; do
  if sudo docker exec "$pg" pg_isready -h 127.0.0.1 -U g4_test -d g4_tests >/dev/null; then break; fi
  sleep 1
done
sudo docker exec "$pg" pg_isready -h 127.0.0.1 -U g4_test -d g4_tests
url=postgresql+psycopg://g4_test@g4-postgres/g4_tests
run() {
  sudo docker run --rm --pull never --network "$net" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --cpus 1 --memory 512m --memory-swap 512m --pids-limit 64 \
    --tmpfs /tmp:rw,size=32m,mode=1777 -v "$root/tests/predictive_isolated:/phase10/tests/predictive_isolated:ro" \
    -v "$root/backend/app:/app/app:ro" -e ENVIRONMENT=test \
    -e DATABASE_URL="$url" -e G4_DATABASE_URL="$url" -e PYTHONDONTWRITEBYTECODE=1 \
    -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 \
    -e PYTHONPATH=/phase10/tests/predictive_isolated:/app \
    --entrypoint "$1" mca-major-project-1-backend:validation-74cced5 "${@:2}"
}
run alembic upgrade head
run python -m unittest -v test_postgres.PostgresTests test_phase10

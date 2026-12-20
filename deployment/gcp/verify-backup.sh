#!/usr/bin/env bash
# Validate a trusted pg_dump -Fc without opening a network or mounting the host.
set -Eeuo pipefail
archive=${1:?Pass a trusted custom-format archive}
manifest=${2:?Pass the corresponding row-count manifest}
test -s "$archive" && test -s "$manifest" || exit 2
db=$(docker run -d --rm --pull never --network none --memory 512m --cpus .5 \
  --tmpfs /var/lib/postgresql/data:rw,size=768m -e POSTGRES_HOST_AUTH_METHOD=trust \
  postgres:17.5-alpine3.21)
trap 'docker stop -t 3 "$db" >/dev/null' EXIT
for attempt in {1..60}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
docker exec "$db" createdb -U postgres validation
docker exec -i "$db" pg_restore -U postgres -d validation --no-owner --no-acl --single-transaction < "$archive"
diff -u "$manifest" <(docker exec -i "$db" psql -XAtq -U postgres -d validation -v ON_ERROR_STOP=1 < "$(dirname "$0")/backup-manifest.sql")
echo "Restore and manifest matched"

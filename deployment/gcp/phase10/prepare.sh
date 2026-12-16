#!/usr/bin/env bash
# Run once inside a private, empty candidate staging directory with candidate.patch.
set -euo pipefail
[[ $PWD == /tmp/phase10-prep-* ]]
src="$HOME/projects/aiops-validation-74cced5/source"
mkdir -p backend/app/{core,services} frontend/src/components
for path in backend/app/core/config.py backend/app/main.py backend/app/services/anomaly_service.py frontend/src/components/DemonstrationMode.tsx compose.gcp.yml compose.gcp-gemini.yml; do
  cp "$src/$path" "$path"
done
git apply candidate.patch
for service in backend frontend; do
  base="mca-major-project-1-$service:validation-74cced5"
  id=$(sudo docker image inspect -f '{{.Id}}' "$base")
  case "$service:$id" in
    backend:sha256:9bf5766ba37e744804c548b07c018bd9ba5cf87c489774a312cb22f580ebf619) ;;
    frontend:sha256:4411467de059c264b01ebfb76e8d52d6087205790b195ec5c45f79e70ac93e17) ;;
    *) exit 2 ;;
  esac
  tag="aiops-phase10-$service:09449d2174ff"
  if sudo docker image inspect "$tag" >/dev/null 2>&1; then exit 3; fi
  printf 'FROM %s\nCOPY . /app/\n' "$base" |
    sudo docker build --pull=false --network none -q -f - -t "$tag" "$service"
done

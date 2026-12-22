# MiniShop — Phases B and C

Standalone FastAPI and HTML/CSS/JavaScript demo. Three original accessories and ten menswear looks with five size-specific SKUs per look. The storefront uses ten locally encoded WebP photographs generated for this project. Buy now adds the selected item and opens the cart for review before simulated checkout. No payment or personal information is collected. All prices and totals
come from the server in integer INR.

## Local execution

With Python 3.13 available, from this directory:

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-test.txt
.venv/Scripts/python -m uvicorn app:app --host 127.0.0.1 --port 8010 --workers 1
```

Open http://127.0.0.1:8010. Run focused tests with:

```powershell
.venv/Scripts/python -m pytest tests -q
```

## API and limits

- `GET /health`, `GET /api/products` (original catalogue), `GET /api/cart`.
- `GET /api/products?collection=menswear` returns ten looks. Send the SKU from each look's sizes map as product_id. Different sizes are separate cart lines.
- `POST /api/cart/add`, `/api/cart/update`: `{ "product_id": "headphones", "quantity": 1 }`.
- `POST /api/cart/remove`: `{ "product_id": "headphones" }`.
- `POST /api/checkout`: `{}`. Confirms the entire cart, clears it atomically, and returns a simulated order.
- POST requests require `X-MiniShop-Request: 1`. Cross-origin access is not enabled.
- Opaque HttpOnly, SameSite=Strict session cookie. Set `MINISHOP_SECURE_COOKIE=true`
  before any future HTTPS audience deployment; false permits loopback HTTP development.
- Maximum 256 sessions, one-hour sliding inactivity expiry,
  ten units per product, and 1 KiB request bodies (including streamed bodies).
- Expired sessions are reclaimed on cart access. Capacity exhaustion returns 503.
- Carts are in memory and disappear on restart. Use exactly one worker. Different
  browser profiles have isolated carts; tabs sharing cookies share one cart.
- Checkout is simulated and has no durable order history. If its response is lost,
  the emptied cart prevents another order, but the confirmation cannot be recovered.

## Docker Compose (Phase C)

From the repository root, retain both existing monitoring overlays and target
only MiniShop. These commands do not rebuild or restart other services:

```powershell
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml config --quiet
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml build minishop
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml up -d --no-deps --no-build minishop
Invoke-RestMethod http://127.0.0.1:8011/health
docker compose ps minishop
docker stats --no-stream mca-major-project-1-minishop-1
```

Open http://127.0.0.1:8011. Port 8010 remains available for the separate browser
test container; these commands do not stop or remove it.

MiniShop uses one Uvicorn worker, a non-root UID, 256 MiB memory with no additional
swap, 0.5 CPU, 64 PIDs, a read-only filesystem and 16 MiB temporary storage.
Logs rotate at 1 MiB with two files. A standard-library HTTP health probe runs
every 30 seconds. There are no database credentials, host mounts or Docker socket.

Only the dedicated MiniShop bridge network is attached. No AIOps service shares
it during Phase C. Phase D can explicitly attach Prometheus to this network for
scraping `minishop:8010`, without attaching MiniShop to the database or shared
monitoring network. That change and the scrape configuration are not included here.

## Phase boundary

MiniShop exposes Prometheus application metrics on a separate listener at port
9100. The shopping listener on port 8010 does not serve `/metrics`; Compose does
not publish port 9100. A Prometheus container on the private `minishop` network
can scrape it. The metrics include bounded route/method/status request counts,
duration histograms, cart operations, checkout outcomes, and availability; no
session/order identifiers are labels. Keep `/metrics` off any future public tunnel.

No ML changes or public tunnel is included. The optional private failure demo
below is disabled by default. Mobile responsive CSS is implemented; actual phone
testing and 1–30-user performance measurements are deferred, not claimed verified.

Existing local backend image may be used purely as an isolated test interpreter,
without building images, installing dependencies, or starting AIOps services:

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 256m --cpus 1 --pids-limit 64 --tmpfs /tmp:rw,size=32m -e PYTHONDONTWRITEBYTECODE=1 -v D:/Projects/MCA-Major-Project-1/minishop:/work:ro -w /work --entrypoint python mca-major-project-1-backend:latest -m pytest tests -q -p no:cacheprovider
```

## Phase F: optional private operator demonstration

Implementation is not deployment approval. Do not run deployment or live demo
commands until separately approved. No ML, alert rules, incident records or
remediation executor are added by this feature.

The normal startup has no demo listener. With `MINISHOP_DEMO_ENABLED=true` and a
valid secret file, the existing single worker also listens on container loopback
`127.0.0.1:9110`. No host port is published. Shopping (8010), private metrics
(9100), and the demo app are dispatched separately. Both shopping and authorized
demo probes write to the same `shop_app.state.metrics` object; Prometheus continues
scraping the existing private 9100 listener. The fixed `demo_probe` counters for
200/500 start at zero. Collect a zero baseline before the approved failure.

The operator secret must be 32–128 printable non-space ASCII bytes (recommend a
cryptographically random 64-character hex token), in a file outside the repository.
Restrict Windows file permissions to the operator; make it readable by container
UID 10001 through the read-only bind mount. Missing, unreadable or invalid files
disable only the demo listener. Secret rotation requires an approved recreation.
Do not print secrets, put them in CLI arguments, or commit them. Set only its
absolute path in `MINISHOP_DEMO_SECRET_PATH`; do not edit the main `.env`.

All endpoints require `Authorization: Bearer <operator-secret>` with constant-time
comparison. Docker access is trusted administrator access, not AIOps role login.
Audience clients and network peers cannot reach container loopback. Never add
this listener or port 9100 to a tunnel. The optional overlay adds no networks.

| Endpoint | Effect |
| --- | --- |
| POST /demo/activate | Arm one failure for 60 seconds; reject active/recent activation |
| POST /demo/probe | Consume one armed failure with 500; otherwise 200 |
| POST /demo/disable | Disarm immediately |
| GET /demo/status | Read armed state and remaining lifetime |

All requests share a 30-per-minute fixed-window limit (including unauthorized
requests); activation has a separate 60-second cooldown. Bodies are limited to
1 KiB and two seconds of receipt. Fixed state and locks prevent unbounded growth
and concurrent double consumption. No sleeping, stress or shopping mutations.
Rate-limit responses are 429, not demo failures. Expiry is checked with monotonic
time on access; no background task is needed. Never blindly retry an activation
or probe whose response was lost: inspect status first.

### Later deployment, only after approval

From the repository root, with an already provisioned secret file:

```powershell
$env:MINISHOP_DEMO_SECRET_PATH = 'D:/PrivateSecrets/minishop-demo-token'
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml -f minishop/compose.demo.yml config --quiet
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml -f minishop/compose.demo.yml build minishop
docker compose -f docker-compose.yml -f monitoring/docker-stats/compose.stage1.yml -f monitoring/docker-stats/compose.stage2.yml -f minishop/compose.demo.yml up -d --no-deps --no-build minishop
```

Record the existing image and container ID before deployment. Build alone does not
change a running container; recreation changes its ID, resets counters and clears
carts. Preserve the old registered resource and Phase E incident. Registration
of the replacement runtime and fresh ML history require separate approval.

After approval, a local operator can read status without displaying the secret:

```powershell
docker compose exec -T minishop python -c "from pathlib import Path; import urllib.request; token=Path('/run/secrets/minishop_demo').read_text().strip(); r=urllib.request.Request('http://127.0.0.1:9110/demo/status',headers={'Authorization':'Bearer '+token}); print(urllib.request.urlopen(r,timeout=3).read().decode())"
```

For separately approved execution use the same in-container client with explicit
POST requests. Handle the expected HTTPError 500 as the controlled result, with
no automatic retry. Do not invoke ML detection. Verify one counter increment,
subsequent probe success, `/health`, and normal shopping separately.

Recovery: the failure disarms on consumption, after 60 seconds, or via authorized
disablement. If the request limit is exhausted, wait for expiry. Disarming does
not reset cumulative error counters. This is not autonomous remediation.
Rollback: under separate deployment approval omit the demo overlay and recreate
only MiniShop, or restore the recorded prior image. This changes identity again;
never delete old resources/incidents or volumes. Remove the external secret only
when explicitly authorized. No production alert/incident behavior is changed.

## Private menswear preview

The GCP preview uses the isolated Compose project `minishop-lookbook` in
`~/minishop-lookbook`. It has no published ports, private demo credentials or
production log mounts. Production remains on its original image because its
read-only app filesystem and pinned runtime ID preclude an in-place upgrade.
Replacing production requires a separate coordinated monitoring rebind.

To reconnect after the two-hour tunnel expires, confirm the preview address
on the VM with the command below. Recheck after any container recreation.

```sh
sudo docker inspect minishop-lookbook-minishop-1 --format '{{.NetworkSettings.Networks.bridge.IPAddress}}'
```

From Windows, substitute the confirmed address if it changed. The separate
loopback address leaves the existing production forward untouched.

```powershell
gcloud.cmd compute ssh yadavpunith390@aiops-server-01 --zone asia-south1-a --tunnel-through-iap --quiet --ssh-flag="-L" --ssh-flag="127.0.0.2:8011:172.17.0.2:8010" --command "sleep 7200"
```

Open http://127.0.0.2:8011/ on the same Windows device. A phone needs its own
authorized access path. Never forward metrics, private controls or Docker.

To roll the preview back on the VM, use its saved previous Compose configuration.
The already deployed production stack is independent of this preview.

```sh
cd ~/minishop-lookbook
sudo docker compose -p minishop-lookbook -f rollback.yml up -d --no-deps --no-build --pull never minishop
```

To return to the verified preview, substitute `candidate.yml` for `rollback.yml`.

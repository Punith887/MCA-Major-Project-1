# Latest Lookbook: isolated mode-button rehearsal

This branch is based on the latest user-pushed Lookbook UI at e2bbf64.
It adds only test fixture files and does not modify, deploy, or fault production.
Use the provisioned, dedicated GCP test VM with no production credentials and
an empty local Docker daemon. All containers remain on an internal network;
only a bounded host-loopback relay exposes the dashboard, API and storefront to
the authorized private IAP SSH tunnel.

Build the frontend from this checkout with VITE_API_BASE_URL set to
http://127.0.0.1:18000/api, and build the new MiniShop image. The backend is
unchanged from Phase 14 and its matching isolated image can be reused.
Run:
```sh
EXPECTED_GCP_PROJECT=aiops-demo-test-7d74b2c2 bash tests/controlled_recovery/dashboard_demo.sh
```

Readiness requires health, real Prometheus metrics, a hidden customer-side
private control surface, and a successful simulated checkout for an actual
menswear SKU. Open the dashboard on 127.0.0.1:15173 and MiniShop on
127.0.0.1:18011 through the already established private tunnel. Never share the
temporary password or publish these services.

The latest production UI intentionally disables fault injection and recovery
re-arming. These protections are not modified here. Select Manual DevOps,
confirm Paused, and use Establish baseline / detect manually in the real UI.
Type FAULT in the test launcher terminal to request one sustained checkout
interruption through the existing owner-only backend fault service. Confirm
a real failed checkout in MiniShop. Immediately click Intelligent AIOps in the
real UI, then type AUTHORIZE in the test launcher terminal to give the
disposable resource one existing-policy owner grant. Neither terminal action
changes modes or directly restarts a container. There is no retry or extension
of an uncertain fault or restart. The owner grant is bounded to the pinned
runtime and requires a confirmed active fault with at least 60 seconds left.

Verify the live incident, execution state, actual broker restart evidence, new
process epoch, and successful checkout after re-adding a product. The fault
automatically expires after 120 seconds; expiry alone is not recovery. Press
Enter on a blank launcher prompt to end the run and collect audit, execution,
observer and relay logs. The run is capped at 15 minutes. Do not share secrets.
Stop the disposable VM when the rehearsal is finished. Offline checkout tests
and startup checks do not certify mode switching or a real automatic restart.

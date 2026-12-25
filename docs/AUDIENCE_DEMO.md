# Isolated audience demonstration: Manual DevOps → Intelligent AIOps

Audience mode extends the existing **disposable** Phase 13C integration fixture; it never changes the public MiniShop deployment, its database, resource bindings, configuration or public tunnel. It is off by default. See [Phase 13C](PHASE13C.md) for the recovery policy, previously recorded isolated evidence and the blocked production rehearsal.

## Run only on a dedicated, disposable Linux validator

The existing cached validation images, Docker, jq, curl, openssl, Python 3 and the Phase 12 fixture prerequisites must be present. Do not run on aiops-server-01, on the MiniShop production host, on a shared Docker daemon, in the production checkout, or with any public port/tunnel. Use a dedicated test VM with no production credentials or existing running/stopped containers. The launcher refuses a Docker daemon containing any existing containers; it does not remove or alter them. The original test-only restart relay is still privileged on its own daemon, so a genuinely disposable host is required. Use the exact reviewed audience-demo branch and a fresh staging directory (the fixture enforces the naming convention).

```bash
work=/tmp/phase12-$(openssl rand -hex 6)
mkdir -m 700 "$work"
git archive HEAD | tar -x -C "$work"
cd "$work"
AUDIENCE_DEMO=1 bash tests/controlled_recovery/run.sh auto13c
```

The optional audience switch publishes **only** the disposable shopping listener to `127.0.0.1:18011`. The script checks that binding, the internal Docker network, healthy shopping, and absence of private control routes before starting any fault. Do not attach Tailscale Funnel, reverse proxies, public ingress, or production networks. If the isolated host is remote, retain the authorized private SSH connection and forward only this loopback port; do not expose it publicly. If the port is already taken or the checks fail, stop; do not rebind another service.

Open http://127.0.0.1:18011/ and prepare to check out. The script waits for Enter for up to 60 seconds. It then automatically runs the existing real detector, mode-setting, authorization and guarded single-restart path in a separate database using a newly created container ID and a private restricted relay. The existing dashboard's **Manual DevOps** and **Intelligent AIOps** buttons use the same mode service; this is an automated integration rehearsal, not a browser-based test of those actual dashboard buttons. There is no dashboard or production API port exposed by this script.

| Terminal phase | What to show in the shopper browser |
|---|---|
| AUDIENCE BASELINE | Add a product and complete a simulated checkout (HTTP 200). |
| AUDIENCE BEFORE | Add a product and try checkout. The real API returns HTTP 500 and the shop displays its error message. No automatic execution in Manual DevOps. |
| AUDIENCE INTELLIGENT AIOPS | The fixture switches the same disposable resource to Intelligent AIOps, authorizes one restart, sends real private probes, and applies the existing three-sample policy. |
| AUDIENCE AFTER | Only printed after verified recovery and a real HTTP 200 probe. Reload the browser (the in-memory cart is cleared by restarting), add a product, and check out successfully. |
| AUDIENCE COMPLETE | The recorder has verified customer recovery. The isolated shop remains available for 30 seconds; the fixture then removes only its own containers and network. |

The browser can show a real API failure, not a fabricated error banner. The storefront is the repository's three-product demonstration MiniShop, not the public storefront. Customers on the public site are unaffected. The synthetic checkout journeys and actual detector/relay evidence still determine PASS/FAIL, never the browser banner. The fault has the existing 120-second expiry and 60-second activation cooldown; the harness rejects recovery if it cannot verify a new process epoch before expiry. It sends at most one scoped restart. No real payments or production data.

## Validation and stop conditions

Abort on missing ownership/binding or any unexpected result; Ctrl+C stops the launcher and triggers the fixture cleanup. The original fixture has an independent bounded relay lifetime and the fault expires even if the launcher fails. Do not retry uncertain dispatch or change the production STOP state. A failed fixture execution is not proof of recovery. Preserve the printed report and relay evidence for review.

A new audience run must pass on the dedicated isolated Docker validator before the presentation; static validation and existing isolated results alone do not certify the new browser exposure. Measure error count, checkout success, detection delay and recovery time from the actual recorder rather than claiming fixed results.

For the smaller offline shopper contract test (with MiniShop dependencies and httpx installed), run `PYTHONPATH=minishop python tests/controlled_recovery/test_audience_checkout.py`. It verifies the actual ASGI responses, cart retention on failure, private route rejection and recovery in a fresh app. It does not execute a real Docker restart or the detector.

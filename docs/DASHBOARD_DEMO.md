# Private dashboard rehearsal

This launcher tests the existing Manual DevOps and Intelligent AIOps UI against
a real disposable MiniShop. It does not deploy or modify production. Use only
the separately provisioned GCP test VM, with an empty local Docker daemon and no
production credentials. The fixture has a private internal Docker network, fresh
database, one scoped restart relay, and three localhost-only published ports.
It refuses a different project/VM, an occupied daemon, and failed readiness.

Prerequisites: Docker, jq, curl, openssl, Python 3, iproute2, and the five
specified local images. Build the application images from this branch and use
the private IAP SSH tunnel. The frontend build argument must be
VITE_API_BASE_URL=http://127.0.0.1:18000/api.

On the dedicated VM, from the branch checkout:

```sh
EXPECTED_GCP_PROJECT=aiops-demo-test-7d74b2c2 bash tests/controlled_recovery/dashboard_demo.sh
```

Open localhost:15173 for the dashboard and localhost:18011 for the shop,
via the private tunnel forwarding ports 15173, 18000 and 18011. The generated
owner password is displayed in the VM terminal only. Never copy it into reports.
The observer records genuine synthetic checkout responses and private
controlled probes; it cannot change a mode, arm a fault or authorize a restart.

Before injecting a fault, verify checkout success, the Manual DevOps mode and
paused automatic monitoring. Establish the manual HTTP-monitor baseline using
the existing UI. Open Autonomous Operations in another dashboard tab and prepare
the one-time restart authorization. Use the existing sustained checkout fault
and confirmation controls. Observe checkout errors. Switch to Intelligent AIOps
and authorize one automatic restart. Verify incident detection, an actual
successful restart execution, and fresh successful checkout (reload and add a
product again). The existing fault expires in 120 seconds; expiry alone is not
successful recovery. Do not prolong or repeat an uncertain restart. There are no
real payments. Keep the VM isolated and never attach a public tunnel.

Ctrl+C or Enter ends the run and cleans up its own containers and network; the
interactive run is capped at 15 minutes. The relay is separately time-limited.
The printed evidence directory includes observer, backend, broker and relay logs
and limited audit and execution records. Do not share temporary credentials or
backend.env. If cleanup reports a warning, inspect the test VM only. Stop the
dedicated VM when finished to limit cost. A live browser rehearsal and review of
actual evidence are required to certify success; static checks alone are not
end-to-end testing.

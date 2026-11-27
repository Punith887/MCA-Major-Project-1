> **Verified deployment update — 22 November 2026:** The approved MiniShop-only
> replacement is complete using the previously tested image. Current container:
> `d016fb5e516e0890a52dafb89d46f5b97e23ea9dc300882cadbc597c7693c484`.
> Health, three products, cart, simulated INR 999 checkout, and empty cart passed.
> Prometheus MiniShop target is UP; cart/checkout HTTP 200 counters are present.
> Fresh CPU/RAM samples carry the new ID (observed CPU 0.31465%, working set
> 33,439,744 bytes; sample age about 16 seconds). These are point-in-time readings.
> Private secret mount, loopback control listener, dedicated network, hardening,
> 0.5 CPU / 256 MiB limits and rollback image are preserved. Other seven container
> IDs, start times and mounts are unchanged. All four historical table fingerprints
> still match. Demo is unarmed and demo HTTP 500 counter is zero. No intentional
> fault was triggered. Registration awaits existing-owner authentication; no
> account or token was created. Earlier deployment-pending and live-scrape-failure
> statements below are superseded by this update. HTTP incident detection and
> automatic recovery remain unfinished. Execution stopped before fault testing.

# Known limitations

- Full Tuesday workflow is not ready. Owner login and MiniShop replacement approval
  are required before completing P0 registration and live metrics verification.
- Live MiniShop scrape currently fails. The fix is tested and built, not deployed.
- Live emergency disable can still be rate limited until the new image is deployed.
  Its one-shot fault expires after 60 seconds; no live activation was performed.
- HTTP incident detection, AIOps ON/OFF, recovery verification/audits and new dashboard
  panels are not implemented. Existing simulations are not autonomous recovery.
- The controlled fault self-clears when consumed. Subsequent health cannot establish
  that a recovery action repaired a persistent service failure.
- Windows Exporter is down. Container CPU/RAM monitoring is separate and working.
- Collector health checks initially exceeded their 5-second timeout, then recovered.
- No phone, LAN, 30-user load, or backup restore test was performed.
- Shopping and control state are in memory and reset on MiniShop recreation.
- Native selected Python is 3.15; tests instead used the existing compatible 3.13
  container image, without installing or changing dependencies.

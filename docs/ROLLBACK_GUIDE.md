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

# Rollback and preservation

Current safety copies (Git-excluded, keep private):

- `.local-backups/20261122/source-before.zip`: tracked and untracked source before edits.
- `.local-backups/20261122/database-before.dump`: PostgreSQL custom dump.
- `.local-backups/20261122/history-baseline.txt`: counts and row fingerprints.
- `.local-backups/20261122/previous-demo-runbook.md`: prior runbook.

The database archive listing was verified; a restore has not been tested.
Do not restore over the live database. Restoration needs explicit approval and a
separate database, followed by validation before any replacement decision.
Backups contain sensitive project data and must not be committed or shared.

No running deployment changed. The former MiniShop image is retained as
`minishop-rollback:20261122` (image ID
`sha256:2d8d06ab072e341938de2dbb13bec45500a7e66eb45f92720d7ab9026cdcd640`).
The newly built latest image contains the two tested fixes. Do not recreate until
approved: recreation resets carts/counters and requires new runtime registration.

For source rollback, extract the two MiniShop files from the source archive to a
temporary review directory and compare before replacing. Preserve all earlier
uncommitted work. Do not use a repository-wide reset.

For a deployment rollback after approval, select the retained image in a temporary
MiniShop-only Compose override, retain the existing overlays and secret mount,
validate configuration, then target only MiniShop with `--no-deps --no-build`.
The old image contains the known metrics and disable defects; prefer fixing forward.
Never remove volumes, prune Docker, or reset PostgreSQL.

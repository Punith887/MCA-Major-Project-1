# ML anomaly memory audit

## Approved two-request live test

Total physical memory: 7975.30 MiB. All timestamps IST on 23 November 2026.

| Stage | Time | Used MiB | Available MiB | Used % | Docker MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| Baseline | 23:10:46 | 7144.61 | 830.70 | 89.58 | 712.20 |
| Preflight | 23:11:35 | 7184.03 | 791.28 | 90.08 | not sampled |
| Last check before request 1 | 23:12:01 | 7232.25 | 743.06 | 90.68 | not sampled |
| Between requests | 23:13:16 | 7072.95 | 902.35 | 88.69 | 736.85 |
| After request 2 | 23:14:35 | 7111.66 | 863.64 | 89.17 | 743.48 |

Request 1: 23:12:19.634–23:12:21.246. A short sampler actually began at 23:12:46, after completion; its minimum was 724.02 MiB. Therefore continuous in-flight RAM coverage for request 1 is not established. The second sampler covered 23:14:06–23:14:34, including request 2 at 23:14:26; initial free RAM 778.09 MiB, minimum 726.00 MiB. No recorded reading breached 700 MiB. Sampling does not establish absolute memory peaks.

| Container | Baseline MiB | Between MiB | After MiB |
| --- | ---: | ---: | ---: |
| Backend | 252.30 | 255.40 | 259.20 |
| Frontend | 181.10 | 181.20 | 180.80 |
| Collector | 13.88 | 13.88 | 14.36 |
| MiniShop | 51.55 | 60.22 | 51.30 |
| Broker | 21.07 | 21.07 | 31.56 |
| Grafana | 89.75 | 90.27 | 89.90 |
| Prometheus | 56.60 | 66.01 | 67.73 |
| PostgreSQL | 45.95 | 48.80 | 48.63 |

Both requests succeeded; backend/PostgreSQL remained healthy. No deployments occurred, so deployment-before/after readings remain not applicable. No further detection requests are authorized by this completed two-request test.

## Earlier isolated-test audit

Measurements are actual snapshots in IST; container figures are Docker working-set measurements, not total Windows/WSL overhead.

| Stage | Timestamp (IST) | Total MiB | Used MiB | Available MiB | Used % | Docker total MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Initial inspection | 2026-11-23 22:54:26 +05:30 | 7975.30 | 6979.58 | 995.72 | 87.51 | 699.81 |
| Before algorithm tests | 2026-11-23 22:57:31 +05:30 | 7975.30 | 7051.25 | 924.05 | 88.41 | 706.04 |
| After algorithm execution* | 2026-11-23 22:59:32 +05:30 | 7975.30 | 7057.66 | 917.65 | 88.49 | 711.47 |
| After backend integration execution* | 2026-11-23 23:00:42 +05:30 | 7975.30 | 7199.25 | 776.06 | 90.27 | 715.50 |
| After real-history inference | 2026-11-23 23:01:19 +05:30 | 7975.30 | 7154.68 | 820.62 | 89.71 | 707.43 |
| After frontend tests and read-only live validation | 2026-11-23 23:02:24 +05:30 | 7975.30 | 7244.02 | 731.28 | 90.83 | 728.88 |

\* Completion output was retrieved after these snapshots; no transient test container appeared in Docker stats. The subsequent snapshots are confirmed after completion. Measurements are not peak-memory profiling and changes cannot be attributed exclusively to tests.

| Container | Initial MiB | Final MiB |
| --- | ---: | ---: |
| Backend | 248.70 | 252.00 |
| Frontend | 168.80 | 181.20 |
| Collector | 13.88 | 13.88 |
| MiniShop | 50.99 | 51.29 |
| Broker | 21.04 | 29.48 |
| Grafana | 90.00 | 89.77 |
| Prometheus | 60.27 | 65.38 |
| PostgreSQL | 46.13 | 45.88 |

Final Windows usage is 264.44 MiB higher than the initial snapshot; Docker total is 29.07 MiB higher. Available RAM stayed above the requested 700 MiB cutoff at measured points, but final headroom is only 31 MiB above that cutoff. No further intensive testing or build is justified before freeing unused browser/editor memory.

Initial Docker snapshot: backend 248.70 MiB; frontend 168.80; collector 13.88; MiniShop 50.99; broker 21.04; Grafana 90.00; Prometheus 60.27; PostgreSQL 46.13. Seven healthy containers; frontend running and has no healthcheck.

Largest Windows process working sets: Memory Compression 1071.2 MiB; vmmemWSL 507.2; Chrome PID 11968 417.0; Code PID 18380 385.2; Code PID 9312 207.5; Chrome PID 12848 203.6; Chrome PID 5500 175.5; Defender 166.2; Codex 135.4; Chrome PID 9768 127.0.

Safety: sequential tests only; existing images; no builds, installations, service stops, memory-limit changes or WSL restart. If available RAM falls below 700 MiB, defer additional intensive work and close unused browser tabs/editor windows manually.

Deployment measurements: not applicable until deployment is explicitly approved. No deployment performed.

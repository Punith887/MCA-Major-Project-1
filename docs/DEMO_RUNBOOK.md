# MCA AIOps demonstration runbook

This runbook demonstrates the locally implemented monitoring, anomaly, incident,
explanation and simulation workflow. It is a local prototype procedure: it does
not deploy cloud resources, call paid APIs, execute remediation, or modify
infrastructure.

## Safe verification commands

Run from the repository root in PowerShell:

```powershell
.\.venv313\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/postgres -q
Push-Location frontend
npm.cmd test -- --run
npm.cmd run build
Pop-Location
kubectl kustomize deployment/kubernetes
docker ps --format '{{.Names}}|{{.Status}}|{{.ID}}'
```

The PostgreSQL concurrency suite is opt-in and requires its explicitly isolated
test database. Do not point it at the project database.

## Browser demonstration against an isolated database

The browser fixture uses in-memory SQLite and the real local Prometheus API. It
must run on separate ports so the existing application and PostgreSQL data are
untouched.

Terminal 1:

```powershell
$env:PYTHONPATH = "$(Resolve-Path 'backend\tests');$(Resolve-Path '.')"
$env:CORS_ORIGINS = 'http://127.0.0.1:5174'
$env:ANOMALY_MINIMUM_SAMPLES = '10' # demo-only override when live history is short
\.venv313\Scripts\python.exe -m uvicorn tests.e2e_app:app --host 127.0.0.1 --port 8001
```

Terminal 2:

```powershell
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8001/api'
Push-Location frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5174
```

Open `http://127.0.0.1:5174`, then sign in with the temporary fixture account:

```text
demo@example.com / DemoOnly-Local-12345
```

Use this sequence:

1. Infrastructure: register the selected live container and optionally register
   the healthy `aiops-backend` Prometheus job.
2. Anomaly Detection: run detection after the fixture has enough real samples;
   confirm the sample count and linked incident.
3. Incidents: select the incident and choose **Explain incident**. Confirm the
   deterministic evidence summary says it is advisory-only and states uncertainty.
4. Choose **Prepare simulation plan**. Confirm the plan lists evidence, has an
   expiry, and requires the approval checkbox.
5. Check the approval box and choose **Approve and simulate**. Confirm the UI
   says no infrastructure action executed and the incident remains open.
6. A second approval attempt must return HTTP 409. Viewer accounts must receive
   HTTP 403 for proposal and approval.

The normal detector minimum is 30 samples. The demo-only value of 10 was used
for the browser evidence because the live collector had only 12 real one-minute
observations during the isolated run. No telemetry was fabricated.

## Boundaries and limitations

- Simulation records an audited outcome only; there is no shell, Docker,
  Kubernetes, cloud, or remediation executor.
- Local explanation generation is disabled by default. The verified browser
  path is the deterministic evidence fallback; the optional loopback Ollama
  path was not run with a real model.
- Windows Exporter is not UP in the current local environment, so host charts
  correctly show unavailable telemetry. Container Prometheus metrics are live.
- Kubernetes manifests were rendered with `kubectl kustomize`; no cluster apply,
  image build, secret creation, cloud deployment, migration, or volume operation
  is part of this demonstration.

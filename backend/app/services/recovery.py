"""A restarted container keeps its Docker ID. Bind recovery to the new process epoch."""
import asyncio
import time

import httpx

from app.services.prometheus_service import PrometheusClient, PrometheusError
from app.services.remediation_executor import ExecutorFailure


def scrape(settings):
    client = PrometheusClient(settings.prometheus_url, timeout_seconds=3)
    try:
        return client.query_minishop_scrape()
    finally:
        client.close()


async def probe():
    async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
        for path in ("/health", "/api/checkout/health"):
            result = await client.get("http://minishop:8010" + path)
            if result.status_code != 200 or result.json() != {"status": "ok"}:
                return False
    return True


async def recover(adapter, proposal, execution_id, settings, check, persist):
    runtime = proposal.runtime_id
    previous = await adapter.identity(runtime)
    policy = getattr(proposal, "policy", {}).get("autonomous")
    if policy and previous > policy["process_start"]:
        raise ExecutorFailure("runtime_changed")
    check()
    sent = time.time()
    started = await adapter.restart(proposal.resource_id, runtime, execution_id, project_id=proposal.project_id)
    if not previous < sent <= started <= time.time():
        raise ExecutorFailure("restart_epoch_unconfirmed")
    evidence = {"runtime_id": runtime, "previous_started_at": previous, "started_at": started,
                "samples": [], "status": "verifying", "recovery_claimed": False}
    persist(evidence)
    samples = evidence["samples"]
    while True:
        check()
        if await adapter.identity(runtime) != started:
            raise ExecutorFailure("runtime_changed")
        try:
            healthy = await probe()
            row = await asyncio.to_thread(scrape, settings) if healthy else None
        except (httpx.HTTPError, PrometheusError, ValueError):
            row = None
        if row is None or row["process_start"] < started or row["sample_time"] < started:
            samples.clear()
        elif row["counter"] != 0:
            raise ExecutorFailure("post_restart_http_errors")
        elif samples and row["process_start"] != samples[0]["process_start"]:
            raise ExecutorFailure("process_changed")
        elif not samples or row["sample_time"] > samples[-1]["sample_time"]:
            samples.append({**row, "http_status": 200, "checkout_status": 200, "up": 1})
            persist(evidence)
            if len(samples) >= 3 and samples[-1]["sample_time"] - samples[0]["sample_time"] >= 15:
                if await adapter.identity(runtime) != started:
                    raise ExecutorFailure("runtime_changed")
                check()
                return {**evidence, "status": "recovered", "recovery_claimed": True}
        await asyncio.sleep(5)

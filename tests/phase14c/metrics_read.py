"""Emit only the read-only telemetry needed by the network-free replay."""
import json
from app.services.prometheus_service import PrometheusClient
from app.core.config import get_settings

client = PrometheusClient(get_settings().prometheus_url)
current = next(r for r in client.query_container_metrics() if r["service"] == "minishop")
identity = current["container_id"]
history = client.query_container_history("minishop:"+identity, lookback_minutes=60)
selector = '{job="docker-containers",project="mca-major-project-1",service="minishop",id="'+identity+'"}'
limits = {}
for op in ("min_over_time", "max_over_time"):
    query = op+"(aiops_container_memory_limit_bytes"+selector+"[60m])"
    limits[query] = client._get_json("/api/v1/query", {"query":query})
print(json.dumps({"current":{k:current[k] for k in ("service","container_id","memory_limit_bytes")},
                  "history":[[x.timestamp.isoformat(),x.features] for x in history], "limits":limits}))

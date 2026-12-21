"""Read host samples only. No tokens or application records are exported."""
from app.api.routes.monitoring import get_host_metrics
from app.core.config import get_settings
from app.services.prometheus_service import PrometheusClient

settings = get_settings()
client = PrometheusClient(settings.prometheus_url)
print(get_host_metrics(10, 15, prometheus=client, settings=settings).model_dump_json())

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_host_provider_defaults_to_windows(monkeypatch):
    monkeypatch.delenv("HOST_METRICS_PROVIDER", raising=False)
    assert Settings(_env_file=None, environment="test").host_metrics_provider == "windows-exporter"


@pytest.mark.parametrize("provider", ["windows-exporter", "node-exporter"])
def test_host_provider_reads_environment(monkeypatch, provider):
    monkeypatch.setenv("HOST_METRICS_PROVIDER", provider)
    assert Settings(_env_file=None, environment="test").host_metrics_provider == provider


def test_host_provider_rejects_unknown_value():
    with pytest.raises(ValidationError, match="host_metrics_provider"):
        Settings(_env_file=None, environment="test", host_metrics_provider="linux")


def test_development_rejects_placeholder_jwt_secret():
    with pytest.raises(ValidationError, match="locally generated"):
        Settings(
            environment="development",
            secret_key="replace-with-a-locally-generated-secret",
        )


def test_production_requires_a_long_generated_jwt_secret():
    with pytest.raises(ValidationError, match="locally generated"):
        Settings(environment="production", secret_key="short-secret")


def test_compose_empty_predictive_binding_is_disabled_and_invalid_uuid_rejected():
    config = Settings(_env_file=None, environment="test", predictive_monitor_resource_id="", predictive_monitor_enabled=False)
    assert config.predictive_monitor_resource_id is None
    assert not config.predictive_monitor_enabled
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="test", predictive_monitor_resource_id="not-a-uuid")

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AIOps Intelligence Platform"
    environment: str = "development"
    database_url: str = "sqlite:///./aiops_dev.db"
    secret_key: SecretStr = SecretStr("")
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    prometheus_url: str = "http://localhost:9090"
    host_metrics_provider: Literal["windows-exporter", "node-exporter"] = "windows-exporter"
    auto_detector_enabled: bool = False
    ml_monitor_enabled: bool = False
    ml_monitor_resource_id: UUID | None = None
    ml_monitor_interval_seconds: int = Field(default=300, ge=60, le=3600)
    ml_monitor_cooldown_seconds: int = Field(default=900, ge=60, le=86400)
    ml_monitor_memory_mib: int = Field(default=512, ge=256, le=1536)
    minishop_sustained_demo_enabled: bool = False
    minishop_demo_enabled: bool = False
    minishop_demo_emergency_disabled: bool = False
    minishop_demo_resource_id: UUID | None = None
    minishop_demo_secret_file: str = ""
    autonomous_recovery_enabled: bool = False
    remediation_restart_enabled: bool = False
    remediation_restart_token_file: str = ""
    remediation_restart_token: SecretStr = Field(default=SecretStr(""), repr=False)
    recovery_timeout_seconds: int = Field(default=120, ge=45, le=180)
    remediation_readonly_enabled: bool = False
    remediation_emergency_disabled: bool = False
    remediation_resource_id: UUID | None = None
    remediation_runtime_id: str = Field(default="", pattern=r"^(?:[a-f0-9]{64})?$")
    remediation_broker_url: Literal["http://127.0.0.1:8099", "http://remediation-broker:8099"] = "http://127.0.0.1:8099"
    remediation_broker_token: SecretStr = Field(default=SecretStr(""), repr=False)
    remediation_broker_token_file: str = ""
    remediation_timeout_seconds: int = Field(default=10, ge=1, le=30)
    remediation_cooldown_seconds: int = Field(default=300, ge=30, le=3600)
    predictive_monitor_enabled: bool = False
    predictive_monitor_interval_seconds: int = Field(
        default=300, ge=300, le=3600
    )
    predictive_monitor_resource_id: UUID | None = None
    log_file: str = ""
    loki_url: str = "http://loki:3100"
    log_search_enabled: bool = False
    log_reader_mode: Literal["file", "loki"] = "loki"
    # Operator-provisioned source -> resource binding. Never inferred from a name.
    log_source_resources: dict[str, UUID] = Field(default_factory=dict)
    log_source_resources_file: str = ""
    log_source_streams: dict[str, str] = Field(default_factory=dict)
    log_require_stream_id: bool = False

    @field_validator("log_source_resources")
    @classmethod
    def validate_log_sources(cls, value):
        if not set(value).issubset({"backend", "minishop"}):
            raise ValueError("Unsupported log source")
        return value

    local_explanation_model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9_.:-]*$")
    # POST insights only; the legacy GET explanation retains its local-only policy.
    automatic_investigation_enabled: bool = False
    insight_provider: Literal["deterministic", "local", "gemini"] = "deterministic"
    gemini_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    gemini_api_key_file: str = ""
    gemini_model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9_.-]*$")
    insight_timeout_seconds: float = Field(default=8, ge=1, le=30, allow_inf_nan=False)
    insight_max_output_tokens: int = Field(default=1024, ge=128, le=2048)
    insight_max_output_chars: int = Field(default=6000, ge=512, le=12000)
    insight_max_concurrent: int = Field(default=1, ge=1, le=4)
    insight_min_interval_seconds: float = Field(default=5, ge=1, le=300, allow_inf_nan=False)
    insight_rate_limit_cooldown_seconds: int = Field(default=60, ge=1, le=300)
    anomaly_lookback_minutes: int = Field(default=60, ge=15, le=1440)
    anomaly_minimum_samples: int = Field(default=30, ge=10, le=10000)
    anomaly_contamination: float = Field(default=0.05, gt=0, lt=0.5)
    anomaly_severity_medium_cpu_cores: float = Field(default=0.5, gt=0, allow_inf_nan=False)
    anomaly_severity_high_cpu_cores: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    anomaly_severity_critical_cpu_cores: float = Field(default=2.0, gt=0, allow_inf_nan=False)
    anomaly_severity_medium_memory_bytes: float = Field(
        default=536_870_912, gt=0, allow_inf_nan=False
    )
    anomaly_severity_high_memory_bytes: float = Field(
        default=1_073_741_824, gt=0, allow_inf_nan=False
    )
    anomaly_severity_critical_memory_bytes: float = Field(
        default=2_147_483_648, gt=0, allow_inf_nan=False
    )
    anomaly_severity_medium_error_rate: float = Field(
        default=0.1, gt=0, allow_inf_nan=False
    )
    anomaly_severity_high_error_rate: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    anomaly_severity_critical_error_rate: float = Field(default=5.0, gt=0, allow_inf_nan=False)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("predictive_monitor_resource_id", "ml_monitor_resource_id", mode="before")
    @classmethod
    def optional_predictive_resource(cls, value):
        # Compose supplies an empty value while the optional scheduler is unbound.
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_secret(self) -> "Settings":
        if self.remediation_restart_token_file:
            try:
                with open(self.remediation_restart_token_file, "rb") as source:
                    raw = source.read(131)
                token = raw.rstrip(b"\r\n")
                if len(raw) > 130 or not re.fullmatch(rb"[A-Za-z0-9_-]{43,128}", token):
                    raise ValueError()
                self.remediation_restart_token = SecretStr(token.decode("ascii"))
            except (OSError, ValueError):
                self.remediation_restart_token = SecretStr("")
        if self.remediation_broker_token_file:
            # An explicit file is authoritative; never fall back to an inline token.
            try:
                with open(self.remediation_broker_token_file, "rb") as source:
                    raw = source.read(131)
                token = raw.rstrip(b"\r\n")
                if len(raw) > 130 or not re.fullmatch(rb"[A-Za-z0-9_-]{43,128}", token):
                    raise ValueError("Invalid broker token file")
                self.remediation_broker_token = SecretStr(token.decode("ascii"))
            except (OSError, ValueError, UnicodeError):
                self.remediation_broker_token = SecretStr("")
        if self.gemini_api_key_file:
            # Operator-owned secret mount only; never a request-supplied path.
            # Missing/invalid optional credentials preserve deterministic fallback.
            try:
                with open(self.gemini_api_key_file, "rb") as source:
                    raw = source.read(513)
                key = raw.strip().decode("ascii")
                if len(raw) > 512 or not re.fullmatch(r"(?:AQ[.])?[A-Za-z0-9_-]+", key):
                    raise ValueError("Invalid key file")
                self.gemini_api_key = SecretStr(key)
            except (OSError, ValueError, UnicodeError):
                self.gemini_api_key = SecretStr("")
        if not set(self.log_source_streams).issubset({"backend", "minishop"}) or any(
            not re.fullmatch(r"[a-f0-9]{32}", value) for value in self.log_source_streams.values()
        ):
            raise ValueError("Log stream IDs must be operator-generated 32-hex identifiers.")
        for metric in ("cpu_cores", "memory_bytes", "error_rate"):
            thresholds = (
                getattr(self, f"anomaly_severity_medium_{metric}"),
                getattr(self, f"anomaly_severity_high_{metric}"),
                getattr(self, f"anomaly_severity_critical_{metric}"),
            )
            if not thresholds[0] < thresholds[1] < thresholds[2]:
                raise ValueError(
                    f"Anomaly severity thresholds for {metric} must increase "
                    "from medium to critical."
                )

        secret = self.secret_key.get_secret_value()
        if self.environment.lower() == "test" and not secret:
            self.secret_key = SecretStr("test-only-secret-key-not-for-production")
        elif len(secret) < 32 or secret.lower().startswith("replace-with-"):
            raise ValueError("Set SECRET_KEY to a locally generated value of at least 32 characters.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


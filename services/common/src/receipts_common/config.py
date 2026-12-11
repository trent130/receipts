"""Environment-backed configuration for local and Azure foundation components."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", case_sensitive=True, populate_by_name=True, frozen=True
    )

    mode: Literal["local", "azure"] = Field(
        default="local", validation_alias=AliasChoices("MODE", "RECEIPTS_MODE")
    )
    llm_mode: Literal["live", "record", "replay"] = Field(
        default="replay", validation_alias="LLM_MODE"
    )
    model_analyst: str = Field(default="", validation_alias="MODEL_ANALYST")
    model_narrator: str = Field(default="", validation_alias="MODEL_NARRATOR")
    model_judge: str = Field(default="", validation_alias="MODEL_JUDGE")
    model_translator: str = Field(default="", validation_alias="MODEL_TRANSLATOR")
    llm_timeout_seconds: float = Field(default=30.0, gt=0, validation_alias="LLM_TIMEOUT_SECONDS")
    llm_max_attempts: int = Field(default=3, ge=1, validation_alias="LLM_MAX_ATTEMPTS")
    llm_backoff_seconds: float = Field(default=0.1, ge=0, validation_alias="LLM_BACKOFF_SECONDS")
    cassette_dir: Path = Field(
        default=Path("tests/cassettes/local"), validation_alias="CASSETTE_DIR"
    )
    telemetry_exporter: Literal["console", "azure_monitor"] = Field(
        default="console", validation_alias="TELEMETRY_EXPORTER"
    )
    # Azure mode endpoints. Empty by default so local mode keeps working with no
    # cloud environment; each service fails closed when it needs one that is unset.
    eventhub_namespace: str = Field(default="", validation_alias="EVENTHUB_NAMESPACE")
    checkpoint_storage_account_url: str = Field(
        default="", validation_alias="CHECKPOINT_STORAGE_ACCOUNT_URL"
    )
    postgres_host: str = Field(default="", validation_alias="POSTGRES_HOST")
    postgres_database: str = Field(default="", validation_alias="POSTGRES_DATABASE")
    keyvault_uri: str = Field(default="", validation_alias="KEYVAULT_URI")
    foundry_project_endpoint: str = Field(default="", validation_alias="FOUNDRY_PROJECT_ENDPOINT")


_ALIASES = {
    "MODE": "mode",
    "RECEIPTS_MODE": "mode",
    "LLM_MODE": "llm_mode",
    "MODEL_ANALYST": "model_analyst",
    "MODEL_NARRATOR": "model_narrator",
    "MODEL_JUDGE": "model_judge",
    "MODEL_TRANSLATOR": "model_translator",
    "LLM_TIMEOUT_SECONDS": "llm_timeout_seconds",
    "LLM_MAX_ATTEMPTS": "llm_max_attempts",
    "LLM_BACKOFF_SECONDS": "llm_backoff_seconds",
    "CASSETTE_DIR": "cassette_dir",
    "TELEMETRY_EXPORTER": "telemetry_exporter",
    "EVENTHUB_NAMESPACE": "eventhub_namespace",
    "CHECKPOINT_STORAGE_ACCOUNT_URL": "checkpoint_storage_account_url",
    "POSTGRES_HOST": "postgres_host",
    "POSTGRES_DATABASE": "postgres_database",
    "KEYVAULT_URI": "keyvault_uri",
    "FOUNDRY_PROJECT_ENDPOINT": "foundry_project_endpoint",
}


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    """Load settings from explicit input or the process environment."""
    if environ is None:
        try:
            return Settings()
        except ValidationError as exc:
            raise ValueError(f"invalid Receipts configuration: {exc}") from exc
    try:
        values = {_ALIASES[name]: value for name, value in environ.items() if name in _ALIASES}
        return Settings(**values)
    except ValidationError as exc:
        raise ValueError(f"invalid Receipts configuration: {exc}") from exc

"""Mode selection: local by default, azure by configuration, nothing else."""

from __future__ import annotations

import pytest

from receipts_common.config import Settings, load_settings

AZURE_ENV = {
    "MODE": "azure",
    "EVENTHUB_NAMESPACE": "receipts-eh.servicebus.windows.net",
    "CHECKPOINT_STORAGE_ACCOUNT_URL": "https://receiptschk.blob.core.windows.net",
    "POSTGRES_HOST": "receipts-pg.postgres.database.azure.com",
    "POSTGRES_DATABASE": "receipts",
    "KEYVAULT_URI": "https://receipts-kv.vault.azure.net/",
    "FOUNDRY_PROJECT_ENDPOINT": "https://receipts.services.ai.azure.com/api/projects/demo",
}


def test_local_defaults_keep_working(monkeypatch):
    for name in ("MODE", "RECEIPTS_MODE", "TELEMETRY_EXPORTER", *AZURE_ENV):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings({})
    assert settings.mode == "local"
    assert settings.telemetry_exporter == "console"
    assert settings.eventhub_namespace == ""
    assert settings.postgres_host == ""


def test_azure_mode_and_cloud_settings_are_accepted():
    settings = load_settings(AZURE_ENV)
    assert settings.mode == "azure"
    assert settings.eventhub_namespace == AZURE_ENV["EVENTHUB_NAMESPACE"]
    assert settings.checkpoint_storage_account_url == AZURE_ENV["CHECKPOINT_STORAGE_ACCOUNT_URL"]
    assert settings.postgres_host == AZURE_ENV["POSTGRES_HOST"]
    assert settings.postgres_database == AZURE_ENV["POSTGRES_DATABASE"]
    assert settings.keyvault_uri == AZURE_ENV["KEYVAULT_URI"]
    assert settings.foundry_project_endpoint == AZURE_ENV["FOUNDRY_PROJECT_ENDPOINT"]


def test_receipts_mode_alias_selects_azure():
    assert load_settings({"RECEIPTS_MODE": "azure"}).mode == "azure"


@pytest.mark.parametrize("mode", ["cloud", "AZURE", "", "prod"])
def test_unknown_mode_fails_closed(mode):
    with pytest.raises(ValueError, match="invalid Receipts configuration"):
        load_settings({"MODE": mode})


def test_unknown_telemetry_exporter_fails_closed():
    with pytest.raises(ValueError, match="invalid Receipts configuration"):
        load_settings({"TELEMETRY_EXPORTER": "jaeger"})


def test_azure_monitor_exporter_is_accepted():
    assert load_settings({"TELEMETRY_EXPORTER": "azure_monitor"}).telemetry_exporter == (
        "azure_monitor"
    )


def test_from_environment_reads_the_process_environment(monkeypatch):
    monkeypatch.setenv("MODE", "azure")
    monkeypatch.setenv("POSTGRES_HOST", "pg.example")
    settings = load_settings()
    assert isinstance(settings, Settings)
    assert settings.mode == "azure"
    assert settings.postgres_host == "pg.example"

"""The built foundation distribution carries migrations and the Azure extras."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _names(requirements: list[str]) -> set[str]:
    return {
        entry.split("[")[0].split(">")[0].split("=")[0].strip().lower()
        for entry in requirements
    }


def test_postgres_migrations_are_package_data():
    package_data = _pyproject()["tool"]["setuptools"]["package-data"]
    assert package_data["receipts_common.store"] == ["migrations/*.sql"]
    migrations = ROOT / "services/common/src/receipts_common/store/migrations"
    assert sorted(path.name for path in migrations.glob("*.sql")) == [
        "001_audit_schema.sql",
        "002_grants.sql",
    ]


def test_azure_dependencies_are_an_extra_not_base_dependencies():
    project = _pyproject()["project"]
    azure = project["optional-dependencies"]["azure"]
    expected = {
        "azure-eventhub",
        "azure-eventhub-checkpointstoreblob",
        "azure-storage-blob",
        "azure-identity",
        "psycopg",
        "azure-monitor-opentelemetry-exporter",
    }
    assert expected <= _names(azure)
    assert _names(project["dependencies"]).isdisjoint(expected)
    assert "psycopg[binary]" in " ".join(azure)

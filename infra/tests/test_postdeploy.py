"""Offline tests for the post-deploy database bootstrap script."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1]
SCRIPT = INFRA / "scripts" / "postdeploy.py"
MIGRATIONS = (
    INFRA.parent / "services" / "common" / "src" / "receipts_common" / "store" / "migrations"
)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_dry_run_prints_the_full_plan_in_order():
    result = run(
        "--host",
        "pg.example.postgres.database.azure.com",
        "--admin-user",
        "ops@example.com",
        "--dry-run",
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout
    assert "pgaadauth_create_principal('receipts_app', false, false)" in output
    first = output.index("001_audit_schema.sql")
    second = output.index("002_grants.sql")
    assert first < second
    assert "no UPDATE/DELETE/TRUNCATE" in output


def test_dry_run_with_object_id_registers_the_role_by_oid():
    result = run(
        "--host",
        "pg.example.postgres.database.azure.com",
        "--admin-user",
        "ops@example.com",
        "--service-object-id",
        "11111111-1111-1111-1111-111111111111",
        "--dry-run",
    )
    assert result.returncode == 0, result.stderr
    assert (
        "pgaadauth_create_principal_with_oid('receipts_app', "
        "'11111111-1111-1111-1111-111111111111', 'service', false, false)"
    ) in result.stdout


def test_host_is_required():
    result = run("--admin-user", "ops@example.com", "--dry-run")
    assert result.returncode != 0
    assert "--host" in result.stderr


def test_missing_migrations_directory_fails_closed(tmp_path):
    result = run(
        "--host",
        "pg.example",
        "--admin-user",
        "ops@example.com",
        "--migrations",
        str(tmp_path),
        "--dry-run",
    )
    assert result.returncode != 0
    assert "no migration SQL files" in result.stderr


def test_non_dry_run_without_az_fails_closed():
    result = run("--host", "pg.example", "--admin-user", "ops@example.com")
    assert result.returncode != 0
    assert "az is required" in result.stderr or "psql is required" in result.stderr


def test_real_migrations_are_discovered():
    names = [path.name for path in sorted(MIGRATIONS.glob("*.sql"))]
    assert names[:2] == ["001_audit_schema.sql", "002_grants.sql"]

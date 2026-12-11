"""Tests for the Postgres grant policy checker."""

from __future__ import annotations

import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1]
ROOT = INFRA.parent
MIGRATIONS = ROOT / "services" / "common" / "src" / "receipts_common" / "store" / "migrations"
sys.path.insert(0, str(INFRA / "tools"))

import check_grants  # noqa: E402

BASE = """
CREATE TABLE receipts.events (doc jsonb NOT NULL);
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA receipts TO receipts_app;
REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA receipts FROM receipts_app;
"""


def errors(sql: str) -> list[str]:
    return [finding.message for finding in check_grants.check_sql(sql) if finding.level == "error"]


def test_repository_migrations_pass():
    assert check_grants.check_migrations(MIGRATIONS) == []


def test_grant_update_is_rejected():
    assert any(
        "UPDATE" in message
        for message in errors(BASE + "GRANT UPDATE ON receipts.events TO receipts_app;\n")
    )


def test_grant_all_is_rejected():
    assert any(
        "ALL" in message
        for message in errors(BASE + "GRANT ALL ON receipts.events TO receipts_app;\n")
    )


def test_grant_to_public_is_rejected():
    assert any(
        "PUBLIC" in message
        for message in errors(BASE + "GRANT SELECT ON receipts.events TO PUBLIC;\n")
    )


def test_missing_revoke_is_rejected():
    sql = BASE.replace(
        "REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA receipts FROM receipts_app;", ""
    )
    assert any("REVOKE" in message for message in errors(sql))


def test_table_without_select_and_insert_is_rejected():
    sql = BASE.replace(
        "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA receipts TO receipts_app;",
        "GRANT SELECT ON ALL TABLES IN SCHEMA receipts TO receipts_app;",
    )
    assert any("INSERT" in message for message in errors(sql))


def test_superuser_role_attribute_inside_do_block_is_rejected():
    sql = BASE + "DO $$ BEGIN CREATE ROLE receipts_app LOGIN SUPERUSER; END; $$;\n"
    assert any("SUPERUSER" in message for message in errors(sql))


def test_alter_role_escalation_is_rejected():
    assert any(
        "ALTER ROLE" in message
        for message in errors(BASE + "ALTER ROLE receipts_app CREATEROLE;\n")
    )


def test_service_role_must_not_own_tables():
    assert any(
        "own" in message
        for message in errors(BASE + "ALTER TABLE receipts.events OWNER TO receipts_app;\n")
    )


def test_dollar_quoted_body_with_semicolons_is_one_statement():
    sql = """
    CREATE FUNCTION f() RETURNS void LANGUAGE plpgsql AS $$
    BEGIN
        PERFORM 1;
        PERFORM 2;
    END;
    $$;
    """
    assert len(check_grants.split_statements(sql)) == 1

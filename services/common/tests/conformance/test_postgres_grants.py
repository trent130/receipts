"""Live proof of the Postgres audit grants against a local Docker Postgres.

Runs only when Docker is available AND the pinned image is already present
locally: the test never pulls from a registry, so it works offline and skips
cleanly everywhere else. It applies the real migrations and asserts that the
service role can INSERT and SELECT but can never UPDATE, DELETE or TRUNCATE.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
MIGRATIONS = ROOT / "services" / "common" / "src" / "receipts_common" / "store" / "migrations"
CLAIMS = ROOT / "contracts" / "examples" / "valid" / "claims.json"
IMAGE = "postgres:16-alpine"
DATABASE = "receipts_test"


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        daemon = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=15)
        image = subprocess.run(
            ["docker", "image", "inspect", IMAGE], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return daemon.returncode == 0 and image.returncode == 0


pytestmark = pytest.mark.skipif(
    not docker_available(),
    reason=f"docker or the local {IMAGE} image is unavailable (tests never pull)",
)


def psql(container: str, sql: str, *, database: str = DATABASE) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            container,
            "psql",
            "-U",
            "postgres",
            "-d",
            database,
            "-v",
            "ON_ERROR_STOP=1",
            "-X",
            "-q",
            "-t",
            "-A",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )


def ok(container: str, sql: str, *, database: str = DATABASE) -> str:
    result = psql(container, sql, database=database)
    assert result.returncode == 0, result.stderr
    return result.stdout


def denied(container: str, sql: str) -> str:
    result = psql(container, sql)
    assert result.returncode != 0, f"expected the database to deny: {sql}"
    combined = f"{result.stdout}\n{result.stderr}"
    assert any(
        expected in combined for expected in ("permission denied", "append-only", "claim revision")
    ), combined
    return combined


def jsonb(document: dict) -> str:
    payload = json.dumps(document, ensure_ascii=False)
    assert "$doc$" not in payload
    return f"$doc${payload}$doc$::jsonb"


@pytest.fixture(scope="module")
def postgres():
    container = f"receipts-grants-{uuid.uuid4().hex[:8]}"
    run = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container,
            "-e",
            "POSTGRES_PASSWORD=receipts",
            IMAGE,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.returncode == 0, run.stderr
    try:
        deadline = time.monotonic() + 90
        initialized = False
        while time.monotonic() < deadline and not initialized:
            logs = subprocess.run(
                ["docker", "logs", container], capture_output=True, text=True, timeout=15
            )
            initialized = "PostgreSQL init process complete" in f"{logs.stdout}\n{logs.stderr}"
            if not initialized:
                time.sleep(0.5)
        if not initialized:
            pytest.fail("Postgres initialization did not complete")
        while time.monotonic() < deadline:
            probe = psql(container, "SELECT 1;", database="postgres")
            if probe.returncode == 0:
                break
            time.sleep(0.5)
        else:
            pytest.fail(f"Postgres did not become ready: {probe.stderr}")
        ok(container, "CREATE DATABASE receipts_test;", database="postgres")
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            ok(container, migration.read_text(encoding="utf-8"))
        yield container
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True, timeout=60)


def test_service_role_can_append_and_read(postgres):
    output = ok(
        postgres,
        "SET ROLE receipts_app;"
        "INSERT INTO receipts.events (match_id, event_id, doc) "
        "VALUES ('ngt-ald-demo01', 'ev_0000001', '{}'::jsonb);"
        "SELECT count(*) FROM receipts.events;",
    )
    assert "1" in output


def test_service_role_cannot_update(postgres):
    denied(
        postgres,
        "SET ROLE receipts_app;"
        "UPDATE receipts.events SET doc = '{}'::jsonb WHERE event_id = 'ev_0000001';",
    )


def test_service_role_cannot_delete(postgres):
    denied(
        postgres,
        "SET ROLE receipts_app;DELETE FROM receipts.events WHERE event_id = 'ev_0000001';",
    )


def test_service_role_cannot_truncate(postgres):
    denied(postgres, "SET ROLE receipts_app; TRUNCATE receipts.events;")


def test_service_role_cannot_create_tables(postgres):
    denied(postgres, "SET ROLE receipts_app; CREATE TABLE receipts.escalation (x int);")


def test_catalog_shows_only_select_and_insert_for_service_role(postgres):
    output = ok(
        postgres,
        "SELECT DISTINCT privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee = 'receipts_app' AND table_schema = 'receipts' ORDER BY 1;",
    )
    privileges = {line.strip() for line in output.splitlines() if line.strip()}
    assert privileges == {"SELECT", "INSERT"}, privileges


def test_append_only_trigger_also_stops_the_migration_identity(postgres):
    denied(postgres, "UPDATE receipts.events SET doc = '{}'::jsonb WHERE event_id = 'ev_0000001';")


def test_claim_revision_guard(postgres):
    claim = json.loads(CLAIMS.read_text(encoding="utf-8"))[0]
    match_id, claim_id = claim["match_id"], claim["claim_id"]
    ok(
        postgres,
        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
        f"VALUES ('{match_id}', '{claim_id}', 1, {jsonb(claim)});",
    )

    revision = copy.deepcopy(claim)
    revision["renderings"].append(
        {
            "lang": "fr",
            "text": "Une chance precoce.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )
    ok(
        postgres,
        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
        f"VALUES ('{match_id}', '{claim_id}', 2, {jsonb(revision)});",
    )

    changed_base = copy.deepcopy(revision)
    changed_base["salience"] = round(changed_base["salience"] - 0.1, 4)
    denied(
        postgres,
        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
        f"VALUES ('{match_id}', '{claim_id}', 3, {jsonb(changed_base)});",
    )

    changed_rendering = copy.deepcopy(revision)
    changed_rendering["renderings"][0]["text"] = "changed"
    denied(
        postgres,
        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
        f"VALUES ('{match_id}', '{claim_id}', 3, {jsonb(changed_rendering)});",
    )

    skipped_revision = copy.deepcopy(revision)
    skipped_revision["renderings"].append(
        {"lang": "sw", "text": "Ushahidi.", "origin": "translated", "human_reviewed": False}
    )
    denied(
        postgres,
        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
        f"VALUES ('{match_id}', '{claim_id}', 5, {jsonb(skipped_revision)});",
    )

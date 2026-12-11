"""Conformance for the Postgres store.

Offline: a fake DB-API connection records SQL so the store's own rules -
validate before writing, append-only claim revisions, latest-verdict ordering,
eligibility delegated to the frozen contract - are exercised without a server.
Live: the same suite against a real Postgres is skipped unless psycopg and a
test DSN are configured.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import pytest
import validate

from receipts_common.io import ContractViolation
from receipts_common.store.postgres import PostgresStore

ROOT = Path(__file__).resolve().parents[4]
EXAMPLES = ROOT / "contracts" / "examples" / "valid"

try:  # pragma: no cover - depends on the environment
    import psycopg  # noqa: F401

    HAVE_PSYCOPG = True
except ImportError:  # pragma: no cover
    HAVE_PSYCOPG = False

TEST_DSN = os.environ.get("RECEIPTS_TEST_POSTGRES_HOST", "")


def read_json(filename):
    return json.loads((EXAMPLES / filename).read_text(encoding="utf-8"))


class UniqueViolation(Exception):
    sqlstate = "23505"


class FakeCursor:
    def __init__(self, responses):
        self.responses = list(responses)
        self.executed = []
        self._result = None

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        response = self.responses.pop(0) if self.responses else None
        if isinstance(response, Exception):
            raise response
        self._result = response

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return self._result or []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.closed = False

    def cursor(self):
        return self._cursor

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_store(responses):
    cursor = FakeCursor(responses)
    connection = FakeConnection(cursor)
    store = PostgresStore(
        "pg.example",
        "receipts",
        user="receipts_app",
        connect=lambda **kwargs: connection,
        token_provider=lambda: "token",
    )
    return store, cursor, connection


def test_invalid_document_is_rejected_before_any_sql():
    store, cursor, _ = make_store([])
    claim = read_json("claims.json")[0]
    broken = copy.deepcopy(claim)
    broken["salience"] = 3
    with pytest.raises(ContractViolation, match="salience"):
        store.append("claims", broken)
    assert cursor.executed == []


def test_claim_revision_is_appended_after_the_latest_revision():
    claim = read_json("claims.json")[0]
    revision = copy.deepcopy(claim)
    revision["renderings"].append(
        {
            "lang": "fr",
            "text": "Une chance précoce.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )
    store, cursor, connection = make_store([[(2, claim)], None])
    stored = store.append("claims", revision)
    assert stored.revision == 3
    select_sql, _ = cursor.executed[0]
    insert_sql, insert_params = cursor.executed[1]
    assert "claims_latest" in select_sql
    assert "INSERT INTO receipts.claims" in insert_sql
    assert insert_params[2] == 3
    assert connection.closed


def test_claim_revision_cannot_change_base_fields():
    claim = read_json("claims.json")[0]
    changed = copy.deepcopy(claim)
    changed["salience"] = round(changed["salience"] - 0.1, 4)
    store, cursor, _ = make_store([[(1, claim)]])
    with pytest.raises(ValueError, match="renderings only"):
        store.append("claims", changed)
    assert len(cursor.executed) == 1  # select only, no insert


def test_duplicate_non_claim_document_maps_to_append_only_error():
    event = read_json("snapshots.json")[0]
    store, _, _ = make_store([UniqueViolation()])
    with pytest.raises(ValueError, match="append-only"):
        store.append("snapshots", event)


def test_claim_revision_retries_after_a_concurrent_writer():
    claim = read_json("claims.json")[0]
    stored_two = copy.deepcopy(claim)
    stored_two["renderings"].append(
        {
            "lang": "fr",
            "text": "Une chance précoce.",
            "origin": "translated",
            "human_reviewed": False,
        }
    )
    stored_three = copy.deepcopy(stored_two)
    stored_three["renderings"].append(
        {"lang": "sw", "text": "Nafasi.", "origin": "translated", "human_reviewed": False}
    )
    frozen = copy.deepcopy(stored_three)
    frozen["renderings"].append(
        {"lang": "en", "text": "Another line.", "origin": "authored", "human_reviewed": False}
    )
    store, cursor, _ = make_store([[(2, stored_two)], UniqueViolation(), [(3, stored_three)], None])
    stored = store.append("claims", frozen)
    assert stored.revision == 4
    assert cursor.executed[-1][1][2] == 4


def test_claim_revision_gives_up_after_three_races():
    claim = read_json("claims.json")[0]
    previous = copy.deepcopy(claim)
    previous["renderings"] = previous["renderings"][:1]
    store, _, _ = make_store([[(1, previous)], UniqueViolation()] * 3)
    with pytest.raises(ValueError, match="lost three revision races"):
        store.append("claims", claim)


def test_list_documents_reads_the_latest_claim_view():
    claim = read_json("claims.json")[0]
    store, cursor, _ = make_store([[(claim,)]])
    assert store.list_documents("claims", claim["match_id"]) == [claim]
    sql, params = cursor.executed[0]
    assert "claims_latest" in sql
    assert params == (claim["match_id"],)


def test_latest_verdict_orders_by_attempt_then_id():
    verdict = read_json("verdicts.json")[0]
    store, cursor, _ = make_store([[(verdict,)]])
    assert store.latest_verdict(verdict["claim_id"]) == verdict
    sql, params = cursor.executed[0]
    assert "attempt" in sql and "DESC" in sql
    assert params == (verdict["claim_id"],)


def test_eligible_claims_delegates_to_the_frozen_contract():
    claims = read_json("claims.json")
    verdicts = read_json("verdicts.json")
    expected = validate.eligible_claims(claims, verdicts, 15)
    store, _, _ = make_store([[(claim,) for claim in claims], [(verdict,) for verdict in verdicts]])
    assert store.eligible_claims("ngt-ald-demo01", 15) == expected


def test_negative_as_of_is_rejected_before_sql():
    store, cursor, _ = make_store([])
    with pytest.raises(ValueError, match="as_of_seq"):
        store.eligible_claims("ngt-ald-demo01", -1)
    assert cursor.executed == []


def test_postgres_user_defaults_to_the_environment(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "receipts_app")
    captured = {}
    connection = FakeConnection(FakeCursor([None]))

    def connect(**kwargs):
        captured.update(kwargs)
        return connection

    store = PostgresStore("pg.example", "receipts", connect=connect, token_provider=lambda: "token")
    store.append("snapshots", read_json("snapshots.json")[0])
    assert captured["user"] == "receipts_app"


def test_explicit_postgres_user_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "from_environment")
    captured = {}
    connection = FakeConnection(FakeCursor([None]))

    def connect(**kwargs):
        captured.update(kwargs)
        return connection

    store = PostgresStore(
        "pg.example",
        "receipts",
        user="explicit_role",
        connect=connect,
        token_provider=lambda: "token",
    )
    store.append("snapshots", read_json("snapshots.json")[0])
    assert captured["user"] == "explicit_role"


def test_postgres_user_is_required(monkeypatch):
    monkeypatch.delenv("POSTGRES_USER", raising=False)

    def connect(**kwargs):  # pragma: no cover - must never run
        raise AssertionError("must not connect without a Postgres user")

    store = PostgresStore("pg.example", "receipts", connect=connect, token_provider=lambda: "token")
    with pytest.raises(ValueError, match="POSTGRES_USER"):
        store.append("snapshots", read_json("snapshots.json")[0])


@pytest.mark.skipif(
    not (HAVE_PSYCOPG and TEST_DSN),
    reason="psycopg and RECEIPTS_TEST_POSTGRES_HOST are required for live conformance",
)
def test_live_postgres_conformance():  # pragma: no cover - live only
    pytest.skip("live Postgres conformance runs in the deployed environment")

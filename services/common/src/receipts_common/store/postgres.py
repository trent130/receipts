"""Azure Database for PostgreSQL append-only DocumentStore.

Implements the same protocol as ``MemoryStore``: documents are validated
before they reach the database, claim revisions may only append renderings,
and reads never expose a claim as verified without a verdict.

Connections use Entra ID authentication: the managed identity (or developer
credential) obtains a Postgres access token that is used as the password.
psycopg and azure-identity are imported lazily so the foundation installs
without them.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import validate as contracts_validate

from ..io import validate_document
from .base import STORE_KINDS, StoredClaimRevision
from .memory import MemoryStore

POSTGRES_TOKEN_SCOPE = "https://ossrdbms-aad.database.azure.com/.default"

_TABLES = {
    "events": ("events", "event_id"),
    "snapshots": ("snapshots", "snapshot_id"),
    "claims": ("claims", "claim_id"),
    "verdicts": ("verdicts", "verdict_id"),
    "overlays": ("overlays", "overlay_id"),
    "recaps": ("recaps", "recap_id"),
    "profiles": ("profiles", "profile_id"),
}


def _load_connect() -> Callable[..., Any]:
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "Postgres support needs psycopg; install the azure dependencies"
        ) from exc
    return psycopg.connect


def _load_credential() -> Any:
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "Postgres support needs azure-identity; install the azure dependencies"
        ) from exc
    return DefaultAzureCredential()


def _json(document: dict[str, Any]) -> str:
    return json.dumps(
        document, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


class PostgresStore:
    """Append-only store backed by the receipts schema in Postgres."""

    def __init__(
        self,
        host: str,
        database: str,
        *,
        user: str | None = None,
        port: int = 5432,
        sslmode: str = "require",
        connect: Callable[..., Any] | None = None,
        credential: Any | None = None,
        token_provider: Callable[[], str] | None = None,
    ) -> None:
        if not host:
            raise ValueError("Postgres host must be non-empty")
        if not database:
            raise ValueError("Postgres database must be non-empty")
        if port < 1:
            raise ValueError("Postgres port must be positive")
        self._host = host
        self._database = database
        self._user = user
        self._port = port
        self._sslmode = sslmode
        self._connect = connect
        self._credential = credential
        self._token_provider = token_provider

    def _resolve_user(self) -> str:
        """The Entra-mapped Postgres role, from the argument or POSTGRES_USER.

        There is no local fallback: PostgresStore is the cloud implementation,
        so an unset role fails closed before any connection is attempted.
        """
        user = self._user or os.environ.get("POSTGRES_USER", "")
        if not user:
            raise ValueError(
                "POSTGRES_USER is required for Postgres connections "
                "(the Entra-mapped runtime role name)"
            )
        return user

    def _token(self) -> str:
        if self._token_provider is not None:
            return self._token_provider()
        if self._credential is None:
            self._credential = _load_credential()
        return self._credential.get_token(POSTGRES_TOKEN_SCOPE).token

    @contextmanager
    def _cursor(self) -> Iterator[Any]:
        connect = self._connect or _load_connect()
        connection = connect(
            host=self._host,
            port=self._port,
            dbname=self._database,
            user=self._resolve_user(),
            password=self._token(),
            sslmode=self._sslmode,
        )
        try:
            with connection:
                with connection.cursor() as cursor:
                    yield cursor
        finally:
            close = getattr(connection, "close", None)
            if callable(close):
                close()

    @staticmethod
    def _raise_mapped(exc: Exception, kind: str) -> None:
        if getattr(exc, "sqlstate", None) == "23505":
            raise ValueError(f"{kind} document is append-only and already exists") from exc
        raise exc

    def append(self, kind: str, doc: dict[str, Any]) -> StoredClaimRevision | dict[str, Any]:
        if kind not in STORE_KINDS:
            raise ValueError(f"unsupported document kind {kind!r}")
        validate_document(kind, doc)
        frozen = copy.deepcopy(doc)
        if kind == "claims":
            return self._append_claim(frozen)
        if kind == "matchstate":
            self._append_matchstate(frozen)
            return frozen
        if kind == "profiles":
            try:
                with self._cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO receipts.profiles (profile_id, doc) VALUES (%s, %s::jsonb)",
                        (frozen["profile_id"], _json(frozen)),
                    )
            except Exception as exc:
                self._raise_mapped(exc, kind)
            return frozen
        table, identity = _TABLES[kind]
        try:
            with self._cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO receipts.{table} (match_id, {identity}, doc) "
                    "VALUES (%s, %s, %s::jsonb)",
                    (frozen["match_id"], frozen[identity], _json(frozen)),
                )
        except Exception as exc:
            self._raise_mapped(exc, kind)
        return frozen

    def _append_matchstate(self, frozen: dict[str, Any]) -> None:
        try:
            with self._cursor() as cursor:
                cursor.execute(
                    "INSERT INTO receipts.matchstate (match_id, as_of_seq, doc) "
                    "VALUES (%s, %s, %s::jsonb)",
                    (frozen["match_id"], frozen["as_of_seq"], _json(frozen)),
                )
        except Exception as exc:
            self._raise_mapped(exc, "matchstate")

    def _append_claim(self, frozen: dict[str, Any]) -> StoredClaimRevision:
        match_id = frozen["match_id"]
        claim_id = frozen["claim_id"]
        last_error: Exception | None = None
        # Two writers can read the same latest revision. The primary key rejects
        # the loser; re-read and retry a bounded number of times.
        for _attempt in range(3):
            try:
                with self._cursor() as cursor:
                    cursor.execute(
                        "SELECT revision, doc FROM receipts.claims_latest "
                        "WHERE match_id = %s AND claim_id = %s",
                        (match_id, claim_id),
                    )
                    row = cursor.fetchone()
                    previous = row[1] if row else None
                    revision = (row[0] + 1) if row else 1
                    if previous is not None:
                        # Same rule as the in-memory store; the database trigger
                        # enforces it again for every writer.
                        MemoryStore._validate_rendering_revision(previous, frozen)
                    cursor.execute(
                        "INSERT INTO receipts.claims (match_id, claim_id, revision, doc) "
                        "VALUES (%s, %s, %s, %s::jsonb)",
                        (match_id, claim_id, revision, _json(frozen)),
                    )
                return StoredClaimRevision(claim_id, revision, copy.deepcopy(frozen))
            except Exception as exc:
                if getattr(exc, "sqlstate", None) == "23505":
                    last_error = exc
                    continue
                self._raise_mapped(exc, "claims")
        raise ValueError(
            f"claims document for {claim_id} lost three revision races"
        ) from last_error

    def list_documents(self, kind: str, match_id: str | None = None) -> list[dict[str, Any]]:
        if kind not in STORE_KINDS:
            raise ValueError(f"unsupported document kind {kind!r}")
        if kind == "claims":
            source = "receipts.claims_latest"
            where = " WHERE match_id = %s" if match_id is not None else ""
        elif kind == "profiles":
            source = "receipts.profiles"
            where = ""
        else:
            source = f"receipts.{_TABLES[kind][0]}"
            where = " WHERE match_id = %s" if match_id is not None else ""
        params: tuple[Any, ...] = (match_id,) if where else ()
        with self._cursor() as cursor:
            cursor.execute(f"SELECT doc FROM {source}{where} ORDER BY seq", params)
            return [row[0] for row in cursor.fetchall()]

    def latest_verdict(self, claim_id: str) -> dict[str, Any] | None:
        if not claim_id:
            raise ValueError("claim_id must be non-empty")
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT doc FROM receipts.verdicts WHERE claim_id = %s "
                "ORDER BY (doc->>'attempt')::integer DESC, doc->>'verdict_id' DESC LIMIT 1",
                (claim_id,),
            )
            row = cursor.fetchone()
            return row[0] if row else None

    def eligible_claims(self, match_id: str, as_of_seq: int) -> list[dict[str, Any]]:
        if as_of_seq < 0:
            raise ValueError("as_of_seq cannot be negative")
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT doc FROM receipts.claims_latest WHERE match_id = %s ORDER BY seq",
                (match_id,),
            )
            claims = [row[0] for row in cursor.fetchall()]
            cursor.execute(
                "SELECT doc FROM receipts.verdicts WHERE match_id = %s ORDER BY seq",
                (match_id,),
            )
            verdicts = [row[0] for row in cursor.fetchall()]
        return contracts_validate.eligible_claims(claims, verdicts, as_of_seq)

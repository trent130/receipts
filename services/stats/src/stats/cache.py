"""Request-keyed snapshot dedupe (requirement 1.4).

The key canonicalises entity and metric order because the requirement treats a
request's metrics as a set. The first document built for a key is stored; every later
identical request returns a deep copy of it. That keeps one ``snap_`` id mapped to one
document, even when callers list the same metrics in a different order.

The cache is deliberately unbounded for the life of a service instance: evicting an
entry would let an identical request allocate a second id. A 90-minute match emits at
most a few thousand small snapshot documents.
"""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable, Hashable, Iterable, Mapping
from typing import Any

SnapshotKey = tuple[Hashable, ...]


def snapshot_key(
    match_id: str,
    as_of_seq: int,
    window: Mapping[str, int],
    entities: Iterable[tuple[str, str, Iterable[str]]],
) -> SnapshotKey:
    """Build the canonical key for one snapshot request."""
    canonical_entities = tuple(
        sorted(
            (entity_type, entity_id, tuple(sorted(metrics)))
            for entity_type, entity_id, metrics in entities
        )
    )
    return (
        match_id,
        as_of_seq,
        window["from_ms"],
        window["to_ms"],
        canonical_entities,
    )


class SnapshotCache:
    """Thread-safe get-or-build map from a canonical request to its document."""

    def __init__(self) -> None:
        self._documents: dict[SnapshotKey, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def get_or_create(
        self,
        key: SnapshotKey,
        build: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Return the document for ``key``, building it once if it is new.

        ``build`` runs under the cache lock so two concurrent identical requests can
        never allocate two ids. The lock is only taken by snapshot creation; recompute
        never touches the cache.
        """
        with self._lock:
            document = self._documents.get(key)
            if document is None:
                document = build()
                self._documents[key] = copy.deepcopy(document)
            return copy.deepcopy(document)

    def get(self, key: SnapshotKey) -> dict[str, Any] | None:
        """Return a defensive copy for an existing key, if present."""
        with self._lock:
            document = self._documents.get(key)
            return None if document is None else copy.deepcopy(document)

    def put_alias(self, key: SnapshotKey, document: Mapping[str, Any]) -> None:
        """Map a canonical request key to an existing document without rebuilding it."""
        with self._lock:
            existing = self._documents.get(key)
            if existing is None:
                self._documents[key] = copy.deepcopy(dict(document))
                return
            if existing["snapshot_id"] != document["snapshot_id"]:
                raise ValueError(
                    "snapshot cache already maps this request to "
                    f"{existing['snapshot_id']}, not {document['snapshot_id']}"
                )

    def seed(self, document: Mapping[str, Any]) -> None:
        """Insert an already-built document under its canonical request key.

        Used by a restarted runner to preserve snapshot ids across process boundaries.
        The document is stored as the first (and only) document for the key; a second
        document with the same request but a different id would break requirement 1.4,
        so it is rejected instead of overwriting the first.
        """
        key = snapshot_key(
            document["match_id"],
            document["as_of_seq"],
            document["window"],
            (
                (
                    entity["subject"]["entity_type"],
                    entity["subject"]["entity_id"],
                    entity["metrics"].keys(),
                )
                for entity in document["entities"]
            ),
        )
        with self._lock:
            existing = self._documents.get(key)
            if existing is None:
                self._documents[key] = copy.deepcopy(document)
                return
            if existing["snapshot_id"] != document["snapshot_id"]:
                raise ValueError(
                    "snapshot cache already maps this request to "
                    f"{existing['snapshot_id']}, not {document['snapshot_id']}"
                )

    def __len__(self) -> int:
        with self._lock:
            return len(self._documents)

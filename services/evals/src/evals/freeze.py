"""Freeze discipline for the read-only test split (requirement 6.1)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import validate as contracts

from receipts_common import jsonio

FREEZE_FILE = "FROZEN.json"


class FrozenSetChanged(ValueError):
    """The test split changed without a set_version bump."""


@dataclass(frozen=True, slots=True)
class FreezeRecord:
    set_id: str
    set_version: str
    labels_sha256: str
    streams: tuple[tuple[str, str], ...]

    def to_dict(self) -> dict:
        return {
            "schema_version": "1.0.0",
            "set_id": self.set_id,
            "set_version": self.set_version,
            "labels_sha256": self.labels_sha256,
            "streams": [{"match_id": match_id, "sha256": sha} for match_id, sha in self.streams],
        }

    @classmethod
    def from_dict(cls, value: dict) -> FreezeRecord:
        return cls(
            set_id=value["set_id"],
            set_version=value["set_version"],
            labels_sha256=value["labels_sha256"],
            streams=tuple((item["match_id"], item["sha256"]) for item in value["streams"]),
        )


def manifest_identity(manifest_path: str | Path) -> FreezeRecord:
    """Content identity of a set, with every manifest hash checked."""
    manifest, _labels, _streams, errors = contracts.load_eval_set(manifest_path)
    if errors:
        raise ValueError("invalid eval set: " + "; ".join(errors[:5]))
    return FreezeRecord(
        set_id=manifest["set_id"],
        set_version=manifest["set_version"],
        labels_sha256=manifest["labels_sha256"],
        streams=tuple(sorted((item["match_id"], item["sha256"]) for item in manifest["streams"])),
    )


def freeze_path_for(manifest_path: str | Path, freeze_path: str | Path | None = None) -> Path:
    return Path(freeze_path) if freeze_path else Path(manifest_path).parent / FREEZE_FILE


def freeze_set(manifest_path: str | Path, freeze_path: str | Path | None = None) -> Path:
    """Record the current test-split identity. Deterministic: no timestamps."""
    record = manifest_identity(manifest_path)
    path = freeze_path_for(manifest_path, freeze_path)
    path.write_text(
        json.dumps(record.to_dict(), indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return path


def check_frozen(manifest_path: str | Path, freeze_path: str | Path | None = None) -> str | None:
    """Fail closed if a frozen set changed in place; return a note on a version bump.

    Changing a test label requires a new ``set_version`` (and a note in the report).
    With the same version, any change to the labels or streams is an error.
    """
    path = freeze_path_for(manifest_path, freeze_path)
    if not path.is_file():
        return None
    frozen = FreezeRecord.from_dict(jsonio.load_file(path))
    current = manifest_identity(manifest_path)
    if frozen.set_id != current.set_id:
        raise FrozenSetChanged(
            f"freeze record is for {frozen.set_id}, but the set is {current.set_id}"
        )
    if frozen.set_version != current.set_version:
        return (
            f"test split moved from set_version {frozen.set_version} "
            f"to {current.set_version}; note the change in the report"
        )
    if (frozen.labels_sha256, frozen.streams) != (
        current.labels_sha256,
        current.streams,
    ):
        raise FrozenSetChanged(
            f"test split {current.set_id} v{current.set_version} changed after freeze; "
            "bump set_version and note the change in the report"
        )
    return None

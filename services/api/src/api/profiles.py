"""In-memory personalization profiles, validated against the profile contract."""

from __future__ import annotations

import copy
import threading

import validate as contracts

SCHEMA_VERSION = "1.0.0"
_IMMUTABLE_KEYS = ("schema_version", "profile_id")


def _preferences(profile: dict) -> dict:
    return {k: v for k, v in profile.items() if k not in _IMMUTABLE_KEYS}


def _slug(value: str) -> str:
    return value.lower().replace("-", "_").replace(" ", "_")


class ProfileConflict(ValueError):
    """A client-supplied profile id already exists with different preferences."""


class ProfileStore:
    """Select-or-create profiles; identical preferences always map to one profile."""

    def __init__(self, initial: list[dict], events: list[dict] | None = None) -> None:
        self._lock = threading.Lock()
        self._events = events
        self._profiles: dict[str, dict] = {}
        for profile in initial:
            errors = contracts.validate_profile(profile)
            if errors:
                raise ValueError(
                    f"initial profile {profile.get('profile_id')} is invalid: {errors[0]}"
                )
            self._profiles[profile["profile_id"]] = copy.deepcopy(profile)

    def list(self) -> list[dict]:
        with self._lock:
            return [
                copy.deepcopy(p)
                for p in sorted(self._profiles.values(), key=lambda p: p["profile_id"])
            ]

    def get(self, profile_id: str) -> dict | None:
        with self._lock:
            profile = self._profiles.get(profile_id)
            return copy.deepcopy(profile) if profile is not None else None

    def find_or_create(self, request: dict) -> dict:
        """Accept a full profile or just preferences; validate before storing."""
        candidate = dict(request)
        candidate.setdefault("schema_version", SCHEMA_VERSION)
        candidate.setdefault("profile_id", self._derive_id(candidate))
        errors = contracts.validate_profile(candidate)
        if errors:
            raise ValueError("; ".join(errors))
        if self._events is not None:
            semantic = contracts.check_profiles([candidate], self._events)
            if semantic:
                raise ValueError("; ".join(semantic))
        with self._lock:
            existing_same_id = self._profiles.get(candidate["profile_id"])
            if (
                existing_same_id is not None
                and _preferences(existing_same_id) != _preferences(candidate)
            ):
                raise ProfileConflict(
                    f"profile {candidate['profile_id']} already exists with different preferences"
                )
            for existing in self._profiles.values():
                if _preferences(existing) == _preferences(candidate):
                    return copy.deepcopy(existing)
            profile = copy.deepcopy(candidate)
            self._profiles[profile["profile_id"]] = profile
            return copy.deepcopy(profile)

    def _derive_id(self, candidate: dict) -> str:
        mode = candidate.get("mode", "casual")
        lang = _slug(str(candidate.get("lang", "en")))
        base = f"prof_{mode}_{lang}"[:32]
        with self._lock:
            taken = set(self._profiles)
        if base not in taken:
            return base
        for n in range(2, 100):
            suffix = f"_{n}"
            candidate_id = base[: 32 - len(suffix)] + suffix
            if candidate_id not in taken:
                return candidate_id
        raise ValueError("profile id space exhausted")

"""Numeric rendering checks that do not need a model."""

from __future__ import annotations

import re
from collections.abc import Mapping

_SHIRT = re.compile(r"\b(?:No\.?\s*)(\d+)\b", re.IGNORECASE)
_NUMBER = re.compile(
    r"(?<![A-Za-z_])(\d+(?:\.\d+)?)(?:\s*(seconds?|s|xG|km/h|km|%))?",
    re.IGNORECASE,
)


def extract_numbers(text: str) -> list[tuple[str, bool]]:
    """Return numeric tokens in text order, flagging shirt-number references."""
    found: list[tuple[int, str, bool, str | None]] = []
    occupied: set[int] = set()
    for match in _SHIRT.finditer(text):
        found.append((match.start(1), match.group(1), True, None))
        occupied.update(range(match.start(), match.end(1)))
    for match in _NUMBER.finditer(text):
        if match.start() in occupied:
            continue
        found.append((match.start(), match.group(1), False, match.group(2)))
    return [(value, shirt) for _, value, shirt, _ in sorted(found)]


def numeric_failure(
    text: str,
    assertion: Mapping,
    *,
    roster_numbers: set[str] | None = None,
    observed_values: set[float] | None = None,
    payload_values: set[float] | None = None,
    time_values: set[int] | None = None,
    time_ranges: list[tuple[int, int]] | None = None,
) -> str | None:
    """Classify an unauthorised numeral as contradiction or unsupported detail."""
    finding = numeric_finding(
        text,
        assertion,
        roster_numbers=roster_numbers,
        observed_values=observed_values,
        payload_values=payload_values,
        time_values=time_values,
        time_ranges=time_ranges,
    )
    return finding[0] if finding else None


def written_at_precision(token: str, values: set[float]) -> bool:
    """True when ``token`` is one of ``values`` written at the token's precision.

    Templates round: a shot with 0.0718 xG renders as "0.07 xG". Requiring exact
    float equality would reject every rounded rendering; matching only the digits
    actually written still rejects an invented "0.08".
    """
    if not values:
        return False
    try:
        float(token)
    except ValueError:
        return False
    decimals = len(token.partition(".")[2])
    return any(f"{value:.{decimals}f}" == token for value in values)


def numeric_finding(
    text: str,
    assertion: Mapping,
    *,
    roster_numbers: set[str] | None = None,
    observed_values: set[float] | None = None,
    payload_values: set[float] | None = None,
    time_values: set[int] | None = None,
    time_ranges: list[tuple[int, int]] | None = None,
) -> tuple[str, str] | None:
    """Return ``(failure code, offending token)`` for the first unauthorised numeral."""
    if not text.strip():
        return None
    allowed = set(roster_numbers or ())
    observed = set(observed_values or ())
    payload = set(payload_values or ())
    times = set(time_values or ())
    ranges = list(time_ranges or ())
    assertion_numbers = _assertion_numbers(assertion)
    matches = sorted(
        (
            match.start(),
            match.group(1),
            match.group(2),
        )
        for match in _NUMBER.finditer(text)
    )
    shirt_starts = {match.start(1) for match in _SHIRT.finditer(text)}
    for token, is_shirt, unit in [
        (token, start in shirt_starts, unit) for start, token, unit in matches
    ]:
        if is_shirt and token in allowed:
            continue
        if token in {"0", "1"}:
            continue
        try:
            number = float(token)
        except ValueError:
            continue
        if any(abs(number - expected) <= 1e-9 for expected in observed):
            continue
        if is_shirt:
            # With a roster every shirt number must be on it; without one, stay permissive.
            if not allowed and number <= 30:
                continue
            return "rendering_contradicts", token
        if any(abs(number - expected) <= 1e-9 for expected in assertion_numbers):
            continue
        if not is_shirt and any(
            number == value or number == value / 1000 or number == value / 1000000
            for value in times
        ):
            continue
        if not is_shirt and any(token == str(value) or token == f"{value:g}" for value in times):
            continue
        if unit and unit.lower() in {"seconds", "second", "s"}:
            seconds_ms = number * 1000
            if any(abs(seconds_ms - value) <= 500 for value in times):
                continue
            if any(start <= seconds_ms <= end for start, end in ranges):
                continue
            return "rendering_contradicts", token
        if written_at_precision(token, payload):
            continue
        if observed and "." in token:
            return "rendering_contradicts", token
        if number >= 1000:
            return "rendering_contradicts", token
        return "rendering_adds_detail", token
    return None


def _assertion_numbers(assertion: Mapping) -> set[float]:
    numbers: set[float] = set()
    for value in (
        assertion.get("value"),
        assertion.get("tolerance"),
        assertion.get("margin_min"),
        assertion.get("min_relative_change"),
    ):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numbers.add(float(value))
    return numbers

"""Latency and scrape output for overlay compilation."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping


class LatencyAccumulator:
    def __init__(self) -> None:
        self._values: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))

    def record(self, kind: str, tier: str, value: int) -> None:
        self._values[kind][tier].append(max(0, int(value)))

    @staticmethod
    def _percentile(values: list[int], fraction: float) -> int:
        if not values:
            return 0
        ordered = sorted(values)
        index = max(0, math.ceil(fraction * len(ordered)) - 1)
        return ordered[index]

    def as_dict(self) -> dict[str, dict[str, dict[str, int]]]:
        return {
            kind: {
                tier: {
                    "p50": self._percentile(values, 0.5),
                    "p95": self._percentile(values, 0.95),
                    "max": max(values),
                    "count": len(values),
                }
                for tier, values in tiers.items()
            }
            for kind, tiers in self._values.items()
        }


def _report(metrics: LatencyAccumulator | Mapping[str, dict[str, dict[str, int]]]):
    return metrics.as_dict() if isinstance(metrics, LatencyAccumulator) else metrics


def metrics_http_response(
    path: str,
    metrics: LatencyAccumulator | Mapping[str, dict[str, dict[str, int]]],
    *,
    density_omitted: int = 0,
    shown_unverified: int = 0,
) -> tuple[int, dict[str, str], str]:
    headers = {"Content-Type": "text/plain; version=0.0.4"}
    if path != "/metrics":
        return 404, headers, "not found\n"
    lines = []
    for kind, tiers in _report(metrics).items():
        for tier, values in tiers.items():
            lines.append(
                f'overlay_latency_ms{{kind="{kind}",tier="{tier}",quantile="p50"}} {values["p50"]}'
            )
            lines.append(
                f'overlay_latency_ms{{kind="{kind}",tier="{tier}",quantile="p95"}} {values["p95"]}'
            )
            lines.append(
                f'overlay_latency_ms{{kind="{kind}",tier="{tier}",quantile="max"}} {values["max"]}'
            )
    lines.append(f"overlay_density_omitted_total {density_omitted}")
    lines.append(f"overlay_shown_unverified_claims_total {shown_unverified}")
    return 200, headers, "\n".join(lines) + "\n"

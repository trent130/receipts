"""OpenTelemetry stage spans with console or Azure Monitor export."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)

_tracer = None

EXPORTERS = ("console", "azure_monitor")


def _azure_monitor_exporter() -> SpanExporter:
    """Build the Azure Monitor trace exporter with Entra ID, never a key.

    The Azure SDKs are imported lazily so local/console operation needs neither
    package. ``APPLICATIONINSIGHTS_RESOURCE_ID`` identifies the Application
    Insights resource the deployment already provisioned.
    """
    resource_id = os.environ.get("APPLICATIONINSIGHTS_RESOURCE_ID", "").strip()
    if not resource_id:
        raise ValueError(
            "APPLICATIONINSIGHTS_RESOURCE_ID is required when TELEMETRY_EXPORTER=azure_monitor"
        )
    try:
        from azure.identity import DefaultAzureCredential
        from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "TELEMETRY_EXPORTER=azure_monitor needs azure-monitor-opentelemetry-exporter "
            "and azure-identity; install the azure extra"
        ) from exc
    return AzureMonitorTraceExporter(
        credential=DefaultAzureCredential(),
        resource_id=resource_id,
    )


def configure_telemetry(
    exporter: str = "console", *, provider: TracerProvider | None = None
) -> TracerProvider:
    """Configure console or Azure Monitor export, or accept a caller's provider."""
    global _tracer
    if exporter not in EXPORTERS:
        raise ValueError(
            f"unknown telemetry exporter {exporter!r}; expected one of {EXPORTERS}"
        )
    if provider is None:
        provider = TracerProvider()
        if exporter == "console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        else:
            provider.add_span_processor(BatchSpanProcessor(_azure_monitor_exporter()))
    _tracer = provider.get_tracer("receipts.foundation")
    return provider


def _get_tracer() -> Any:
    global _tracer
    if _tracer is None:
        configure_telemetry()
    return _tracer


@contextmanager
def stage_span(
    stage: str,
    *,
    match_id: str | None = None,
    claim_id: str | None = None,
    overlay_id: str | None = None,
) -> Iterator[trace.Span]:
    """Emit a stage span carrying identifiers and measured wall duration."""
    if stage not in {"interpret", "explain", "verify", "render"}:
        raise ValueError(f"unknown pipeline stage {stage!r}")
    started = time.perf_counter()
    with _get_tracer().start_as_current_span(stage) as span:
        for name, value in (
            ("match_id", match_id),
            ("claim_id", claim_id),
            ("overlay_id", overlay_id),
        ):
            if value is not None:
                span.set_attribute(name, value)
        try:
            yield span
        finally:
            span.set_attribute("duration_ms", (time.perf_counter() - started) * 1000)

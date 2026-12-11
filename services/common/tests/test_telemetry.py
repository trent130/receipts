"""Telemetry exporter selection: console offline, Azure Monitor only by config."""

from __future__ import annotations

import sys
import types

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from receipts_common import telemetry
from receipts_common.telemetry import configure_telemetry, stage_span


@pytest.fixture(autouse=True)
def _restore_tracer():
    previous = telemetry._tracer
    yield
    telemetry._tracer = previous


def test_console_exporter_is_the_default_and_still_traces():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    assert configure_telemetry(provider=provider) is provider
    with stage_span("render", overlay_id="ov_0000001"):
        pass
    spans = exporter.get_finished_spans()
    assert [span.name for span in spans] == ["render"]
    assert spans[0].attributes["overlay_id"] == "ov_0000001"


def test_unknown_exporter_fails_closed():
    with pytest.raises(ValueError, match="unknown telemetry exporter"):
        configure_telemetry("jaeger")


def test_azure_monitor_requires_the_resource_id(monkeypatch):
    monkeypatch.delenv("APPLICATIONINSIGHTS_RESOURCE_ID", raising=False)
    with pytest.raises(ValueError, match="APPLICATIONINSIGHTS_RESOURCE_ID"):
        configure_telemetry("azure_monitor")


def test_azure_monitor_without_dependency_fails_clearly(monkeypatch):
    monkeypatch.setenv("APPLICATIONINSIGHTS_RESOURCE_ID", "/subscriptions/x/components/y")
    try:
        import azure.identity  # noqa: F401
        import azure.monitor.opentelemetry.exporter  # noqa: F401
    except ImportError:
        pass
    else:
        pytest.skip("Azure telemetry dependencies are installed; the missing path cannot run")
    with pytest.raises(RuntimeError, match="azure-monitor-opentelemetry-exporter"):
        configure_telemetry("azure_monitor")


def _install_fake_azure(monkeypatch) -> dict:
    seen: dict = {}

    class FakeCredential:
        pass

    class FakeExporter:
        def __init__(self, **kwargs):
            seen.update(kwargs)

        def export(self, spans):
            return None

        def shutdown(self):
            pass

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            return True

    modules = {
        "azure": types.ModuleType("azure"),
        "azure.identity": types.ModuleType("azure.identity"),
        "azure.monitor": types.ModuleType("azure.monitor"),
        "azure.monitor.opentelemetry": types.ModuleType("azure.monitor.opentelemetry"),
        "azure.monitor.opentelemetry.exporter": types.ModuleType(
            "azure.monitor.opentelemetry.exporter"
        ),
    }
    modules["azure.identity"].DefaultAzureCredential = FakeCredential
    modules["azure.monitor.opentelemetry.exporter"].AzureMonitorTraceExporter = FakeExporter
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return seen


def test_azure_monitor_uses_default_credential_and_resource_id(monkeypatch):
    seen = _install_fake_azure(monkeypatch)
    monkeypatch.setenv("APPLICATIONINSIGHTS_RESOURCE_ID", "/subscriptions/x/components/y")
    provider = configure_telemetry("azure_monitor")
    try:
        assert seen["resource_id"] == "/subscriptions/x/components/y"
        assert type(seen["credential"]).__name__ == "FakeCredential"
    finally:
        provider.shutdown()


def test_caller_provider_is_used_as_is():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    assert configure_telemetry("console", provider=provider) is provider
    with stage_span("verify"):
        pass
    assert [span.name for span in exporter.get_finished_spans()] == ["verify"]

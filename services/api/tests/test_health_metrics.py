"""Probe endpoints: liveness never depends on fixtures, metrics are the contract."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.metrics import Metrics

_SAMPLE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*(\{.*\})? -?\d+(\.\d+)?$")


class _Exploding:
    """Any attribute access means liveness read fixture state; that is a bug."""

    def __getattr__(self, name: str):
        raise AssertionError(f"liveness touched fixture state: {name}")


def _series(body: str) -> dict[str, float]:
    values = {}
    for line in body.splitlines():
        if not line or line.startswith("#"):
            continue
        name, _, value = line.partition(" ")
        values[name] = float(value)
    return values


def test_healthz_is_liveness_only(client, app):
    app.state.world = _Exploding()
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_survives_broken_fixtures(tmp_path):
    app = create_app(tmp_path)  # no fixture files at all
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/healthz").json() == {"status": "ok"}
        health = client.get("/health")
        assert health.status_code == 503
        assert health.json()["status"] == "unavailable"
        assert "missing" in health.json()["error"]
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "receipts_judge_available 0" in metrics.text
        assert client.get("/matches").status_code == 404


def test_metrics_expose_the_documented_families(client, world):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "version=0.0.4" in response.headers["content-type"]
    body = response.text
    assert body.endswith("\n")

    values = _series(body)
    counts = {
        "events": len(world.events),
        "snapshots": len(world.snapshots),
        "claims": len(world.claims),
        "verdicts": len(world.verdicts),
        "overlays": len(world.overlays),
        "matchstate": 1,
        "recaps": 1,
    }
    for topic, count in counts.items():
        assert values[f'receipts_documents_published_total{{topic="{topic}"}}'] == count

    statuses = [verdict["status"] for verdict in world.verdicts]
    for status in set(statuses):
        assert values[f'receipts_verdicts_total{{status="{status}"}}'] == statuses.count(status)

    assert 'receipts_documents_rejected_total{topic="claims"} 0' not in body
    assert values["receipts_judge_available"] == 1
    assert 'receipts_overlay_latency_ms{kind="lower_third",tier="narrative"}' in body
    assert 'receipts_overlay_latency_ms{kind="stat_card",tier="fast"}' in body


def test_metrics_are_deterministic(client):
    assert client.get("/metrics").content == client.get("/metrics").content


def test_every_metrics_line_is_prometheus_text(client):
    for line in client.get("/metrics").text.splitlines():
        if line and not line.startswith("#"):
            assert _SAMPLE.match(line), line


def test_injection_counts_the_two_new_verdicts(client):
    before = _series(client.get("/metrics").text)
    injection = client.post("/demo/inject", json={"claim_id": "cl_0000001"}).json()
    after = _series(client.get("/metrics").text)
    rejected = 'receipts_verdicts_total{status="rejected"}'
    verified = 'receipts_verdicts_total{status="verified"}'
    assert after[rejected] == before.get(rejected, 0) + 1
    assert after[verified] == before.get(verified, 0) + 1
    assert injection["rejection"]["status"] == "rejected"
    assert injection["verification"]["status"] == "verified"


def test_unknown_metric_or_labels_fail_closed():
    metrics = Metrics()
    with pytest.raises(ValueError, match="unknown metric"):
        metrics.increment("receipts_not_a_metric")
    with pytest.raises(ValueError, match="takes labels"):
        metrics.increment("receipts_documents_published_total", {"topicx": "claims"})
    with pytest.raises(ValueError, match="cannot decrease"):
        metrics.increment("receipts_documents_published_total", {"topic": "claims"}, -1)
    with pytest.raises(ValueError, match="not a gauge"):
        metrics.set_gauge("receipts_documents_published_total", 1, {"topic": "claims"})
    with pytest.raises(ValueError, match="not a counter"):
        metrics.increment("receipts_judge_available")


def test_label_values_are_escaped():
    metrics = Metrics()
    metrics.published('line"one\nnext')
    assert 'topic="line\\"one\\nnext"' in metrics.render()

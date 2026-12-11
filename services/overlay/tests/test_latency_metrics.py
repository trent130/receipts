from __future__ import annotations

from overlay.metrics import LatencyAccumulator, metrics_http_response


def test_latency_percentiles_are_per_kind_and_tier():
    metrics = LatencyAccumulator()
    for value in (10, 20, 30, 40, 50):
        metrics.record("lower_third", "fast", value)
    for value in (100, 200):
        metrics.record("lower_third", "narrative", value)

    report = metrics.as_dict()
    assert report["lower_third"]["fast"] == {"p50": 30, "p95": 50, "max": 50, "count": 5}
    assert report["lower_third"]["narrative"] == {
        "p50": 100,
        "p95": 200,
        "max": 200,
        "count": 2,
    }


def test_metrics_http_response_is_scrapeable_and_404_safe():
    metrics = LatencyAccumulator()
    metrics.record("stat_card", "fast", 12)
    status, headers, body = metrics_http_response("/metrics", metrics, density_omitted=3)

    assert status == 200
    assert headers["Content-Type"].startswith("text/plain")
    assert "overlay_latency_ms" in body
    assert 'kind="stat_card"' in body
    assert "overlay_density_omitted_total 3" in body
    assert metrics_http_response("/nope", metrics)[0] == 404

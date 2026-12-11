"""Offline tests for the deployed smoke test against a local fake API."""

from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

INFRA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(INFRA / "scripts"))

import smoke  # noqa: E402

TOPICS = smoke.TOPICS


class Handler(http.server.BaseHTTPRequestHandler):
    topics = TOPICS
    rejected = 0
    started = False
    metrics_calls = 0
    partial_first = False

    def _send(self, status: int, body: str) -> None:
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def do_GET(self):  # noqa: N802 - stdlib API
        if self.path == "/healthz":
            self._send(200, "ok")
        elif self.path == "/metrics":
            Handler.metrics_calls += 1
            topics = Handler.topics
            if Handler.partial_first and Handler.metrics_calls == 1:
                topics = topics[:1]
            lines = [
                "# HELP receipts_documents_published_total documents",
                "# TYPE receipts_documents_published_total counter",
            ]
            if Handler.started:
                lines += [
                    f'receipts_documents_published_total{{topic="{topic}"}} 2' for topic in topics
                ]
            else:
                lines += [
                    f'receipts_documents_published_total{{topic="{topic}"}} 0' for topic in topics
                ]
            lines.append(f"receipts_documents_rejected_total {Handler.rejected}")
            lines.append("receipts_documents_deadlettered_total 0")
            self._send(200, "\n".join(lines) + "\n")
        else:
            self._send(404, "not found")

    def do_POST(self):  # noqa: N802 - stdlib API
        if self.path == "/demo/start":
            length = int(self.headers.get("Content-Length", "0"))
            self.request_body = json.loads(self.rfile.read(length) or b"{}")
            Handler.started = True
            self._send(200, "{}")
        else:
            self._send(404, "not found")

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    Handler.topics = TOPICS
    Handler.rejected = 0
    Handler.started = False
    Handler.metrics_calls = 0
    Handler.partial_first = False
    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


METRICS = """
# HELP receipts_documents_published_total documents
# TYPE receipts_documents_published_total counter
receipts_documents_published_total{topic="events"} 4
receipts_documents_published_total{topic="claims"} 2
receipts_documents_rejected_total 0
receipts_documents_deadlettered_total 0
"""


def test_parse_metrics_reads_labels_and_values():
    metrics = smoke.parse_metrics(METRICS)
    assert ("topic", "events") in metrics[smoke.PUBLISHED][0][0].items()
    assert smoke._total(metrics, smoke.PUBLISHED, topic="events") == 4
    assert smoke._total(metrics, smoke.PUBLISHED, topic="claims") == 2
    assert smoke._total(metrics, smoke.REJECTED) == 0


def test_check_metrics_passes_when_all_topics_have_documents():
    metrics = smoke.parse_metrics(
        "\n".join([f'receipts_documents_published_total{{topic="{topic}"}} 1' for topic in TOPICS])
    )
    assert smoke.check_metrics(metrics) == []


def test_check_metrics_reports_missing_topic_and_rejects():
    metrics = smoke.parse_metrics(
        "\n".join(
            [f'receipts_documents_published_total{{topic="{topic}"}} 1' for topic in TOPICS[1:]]
            + ["receipts_documents_rejected_total 2", "receipts_documents_deadlettered_total 1"]
        )
    )
    problems = smoke.check_metrics(metrics)
    assert any(TOPICS[0] in problem for problem in problems)
    assert any("rejected" in problem for problem in problems)
    assert any("dead-lettered" in problem for problem in problems)


def test_full_smoke_flow_passes_against_fake_api(server):
    Handler.partial_first = True
    assert smoke.main(["--base-url", server, "--timeout", "5", "--interval", "0.05"]) == 0
    assert Handler.started
    assert Handler.metrics_calls >= 2


def test_smoke_fails_when_documents_are_rejected(server):
    Handler.rejected = 3
    with pytest.raises(SystemExit, match="rejected"):
        smoke.main(["--base-url", server, "--timeout", "5", "--interval", "0.05"])


def test_dry_run_prints_the_plan(capsys):
    assert smoke.main(["--base-url", "https://api.example", "--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "https://api.example/healthz" in output
    assert "speed=20x" in output
    assert "rejected" in output


def test_invalid_stream_settings_are_rejected():
    with pytest.raises(SystemExit):
        smoke.main(["--base-url", "https://api.example", "--minutes", "0", "--dry-run"])
    with pytest.raises(SystemExit):
        smoke.main(["--base-url", "https://api.example", "--speed", "0", "--dry-run"])

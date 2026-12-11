"""Tests for the pre-warm script: plan, health probing and fail-closed rules."""

from __future__ import annotations

import http.server
import subprocess
import sys
import threading
from pathlib import Path

import pytest

INFRA = Path(__file__).resolve().parents[1]
SCRIPT = INFRA / "scripts" / "prewarm.py"
sys.path.insert(0, str(INFRA / "scripts"))

import prewarm  # noqa: E402


class Handler(http.server.BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):  # noqa: N802 - stdlib API
        if self.path == "/healthz":
            self.send_response(Handler.status)
            self.end_headers()
            self.wfile.write(b"ok")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    Handler.status = 200
    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


def test_probe_health_succeeds(server):
    prewarm.probe_health(server, attempts=1, delay=0)


def test_probe_health_fails_when_unhealthy(server):
    Handler.status = 500
    with pytest.raises(SystemExit, match="did not become healthy"):
        prewarm.probe_health(server, attempts=2, delay=0)


def test_warmup_event_is_a_valid_contract_event():
    event = prewarm.load_warmup_event(prewarm.DEFAULT_EVENT_FILE)
    assert event["match_id"]
    assert event["event_id"]


def test_dry_run_prints_the_plan():
    result = run("--base-url", "https://api.example", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "https://api.example/healthz" in result.stdout
    assert "publish the first validated event" in result.stdout
    assert "EVENTHUB_NAMESPACE" in result.stdout


def test_base_url_is_required():
    result = run("--dry-run")
    assert result.returncode != 0
    assert "--base-url" in result.stderr


def test_real_run_without_namespace_fails_closed():
    result = run("--base-url", "http://127.0.0.1:1")
    assert result.returncode != 0
    assert "EVENTHUB_NAMESPACE" in result.stderr


def test_negative_delay_is_rejected():
    result = run("--base-url", "https://api.example", "--delay", "-1", "--dry-run")
    assert result.returncode != 0
    assert "--delay" in result.stderr

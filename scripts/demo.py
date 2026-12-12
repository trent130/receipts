"""End-to-end demo orchestration (spec 09).

Runs the real merged services in order over one validated stream:

    generator stream -> stats -> verifier (through the agents workflow)
                     -> overlay -> exported run -> check_run -> api/web

Local mode is fully offline: an in-process ``LocalEventBus`` and ``MemoryStore``,
the committed demo cut (or a generated match), replay-safe agents (rules path,
no live model calls) and the built web app served from ``apps/web/dist``.
Cloud mode swaps the bus and store for the Azure implementations from
``receipts_common`` when ``MODE=azure`` and the endpoints are configured.

The run is exported as JSONL per topic so ``scripts/check_run.py`` can validate
it independently of this process. Same inputs give the same documents; only
wall-clock fields (event ``emitted_at``, overlay ``latency``, verdict
``latency_ms``) vary.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SERVICE_SRC = (
    "common",
    "generator",
    "stats",
    "verifier",
    "agents",
    "overlay",
    "evals",
    "api",
)

DEMO_CUT = ROOT / "tests" / "golden" / "demo-20min.jsonl"
DEMO_CONFIG = ROOT / "config" / "demo.json"
WEB_DIST = ROOT / "apps" / "web" / "dist"
FIXTURE_DIR = ROOT / "contracts" / "examples" / "valid"

def _bootstrap() -> None:
    """Make the uninstalled service packages importable in one process."""
    for name in SERVICE_SRC:
        path = ROOT / "services" / name / "src"
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))


_bootstrap()


def _quiet_telemetry() -> None:
    from opentelemetry.sdk.trace import TracerProvider

    from receipts_common.telemetry import configure_telemetry

    configure_telemetry("console", provider=TracerProvider())


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _write_jsonl(path: Path, documents: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for document in documents:
            handle.write(
                json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
                + "\n"
            )


def _write_json(path: Path, document: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _unique(documents: list[dict], key) -> list[dict]:
    seen: dict[Any, dict] = {}
    for document in documents:
        seen[key(document)] = document
    return list(seen.values())


# ---------------------------------------------------------------------- inputs
def load_events(minutes: int, cut: Path = DEMO_CUT) -> list[dict]:
    """The demo cut's first ``minutes``, or a generated match for a longer run."""
    if not cut.is_file():
        raise SystemExit(f"demo cut {cut} is missing; run make accept-generator first")
    events = _read_jsonl(cut)
    cut_minutes = events[-1]["match_time_ms"] / 60_000
    if minutes <= cut_minutes:
        limit = minutes * 60_000
        selected = [event for event in events if event["match_time_ms"] <= limit]
        if len(selected) < 2:
            raise SystemExit(f"--minutes {minutes} leaves too few events")
        return selected
    from generator.simulation import generate_match

    seed = json.loads(DEMO_CONFIG.read_text(encoding="utf-8"))["seed"]
    return generate_match(seed, minutes, 1)


def demo_profiles(events: list[dict]) -> list[dict]:
    """Fixed profiles for the demo (requirement 4.2): no randomness, match-valid."""
    metadata = events[0]["payload"]
    teams = [team["team_id"] for team in metadata["teams"]]
    players = [player["player_id"] for player in metadata["players"]]
    return [
        {
            "schema_version": "1.0.0",
            "profile_id": "prof_analyst_en",
            "mode": "analyst",
            "lang": "en",
            "favorite_team_ids": [teams[0]],
            "favorite_player_ids": [],
            "focus": {"kind": "metric", "metric": "pressure_index"},
            "density": "rich",
        },
        {
            "schema_version": "1.0.0",
            "profile_id": "prof_casual_sw",
            "mode": "casual",
            "lang": "sw",
            "favorite_team_ids": [teams[1]],
            "favorite_player_ids": [players[5]],
            "focus": {"kind": "player", "player_id": players[5]},
            "density": "minimal",
        },
    ]


# ---------------------------------------------------------------------- adapters
class RealVerifierAdapter:
    """Give the agents workflow the interface it expects around spec 03's Verifier.

    The merged Verifier speaks ``check(claim)``; the agents workflow speaks
    ``verify(claim, attempt=, events=, snapshots=)``. The adapter keeps the real
    Verifier and never invents a verdict: a pending or crashing check becomes a
    pending work item (fail closed).
    """

    def __init__(self, verifier) -> None:
        self.verifier = verifier
        self.pending: list[dict] = []

    def verify(self, claim, *, attempt, events, snapshots):
        from agents.workflow import _StageUnavailable

        self.verifier.claims[claim["claim_id"]] = claim
        try:
            verdict = self.verifier.check(claim)
        except RuntimeError as exc:
            self.pending.append({"claim_id": claim["claim_id"], "error": str(exc)})
            raise _StageUnavailable(
                f"verifier could not judge {claim['claim_id']}: {exc}"
            ) from exc
        if verdict is None:
            self.pending.append(
                {"claim_id": claim["claim_id"], "error": "verifier returned no verdict"}
            )
            raise _StageUnavailable(f"verifier is pending for {claim['claim_id']}")
        return verdict


class NoticeFilteringSubscription:
    """Hide schema-less threshold notices from one consumer (see contract issues)."""

    def __init__(self, inner, drop) -> None:
        self.inner = inner
        self.drop = drop

    def poll(self, timeout: float | None = None):
        while True:
            record = self.inner.poll(timeout)
            if record is None:
                return None
            if self.drop(record.doc):
                self.inner.commit(record.offset)
                continue
            return record

    def commit(self, offset: int) -> None:
        self.inner.commit(offset)


class NoticeFilteringBus:
    """Delegate a bus, dropping notices on the snapshots topic for one consumer.

    The overlay consumer in this build reads a notice's ``metric`` (an indicator
    name) as a snapshot metric name, so a speed notice fails. Notices are an
    internal convention with no contract schema; the snapshots themselves still
    drive threshold overlays. Recorded in docs/contract-issues.md.
    """

    def __init__(self, inner, drop) -> None:
        self.inner = inner
        self.drop = drop

    def publish(self, topic, key, document):
        return self.inner.publish(topic, key, document)

    def subscribe(self, topic, group, from_offset: int = 0):
        subscription = self.inner.subscribe(topic, group, from_offset)
        if topic == "snapshots":
            return NoticeFilteringSubscription(subscription, self.drop)
        return subscription

    def records(self, topic):
        return self.inner.records(topic)


class WallClock:
    def now(self) -> str:
        return _utc_now()


# ---------------------------------------------------------------------- pipeline
def _stream(events: list[dict], bus, speed: float, max_pace_seconds: float) -> float:
    """Publish through the generator's real streaming path; return pacing seconds."""
    from generator.streaming import StreamControl, stream_events

    duration_s = events[-1]["match_time_ms"] / 1000
    effective = speed
    if speed > 0 and max_pace_seconds > 0 and duration_s / speed > max_pace_seconds:
        effective = duration_s / max_pace_seconds
    noop = lambda _seconds: None  # noqa: E731 - unpaced replay
    sleep = noop if speed <= 0 else time.sleep
    control = None if speed <= 0 else StreamControl()
    started = time.monotonic()
    stream_events(
        events,
        bus,
        speed=effective if effective > 0 else 1.0,
        sleep=sleep,
        control=control,
    )
    return time.monotonic() - started


def run_pipeline(
    events: list[dict],
    *,
    speed: float = 20.0,
    max_pace_seconds: float = 120.0,
    bus=None,
    store=None,
) -> dict[str, Any]:
    """Stream one match through stats -> agents/verifier -> overlay."""
    from agents.ids import ClaimIdAllocator
    from agents.pipeline import AgentPipeline
    from overlay.runner import OverlayRunner
    from stats.runner import StatsRunner
    from stats.standing import ThresholdConfig
    from verifier.service import Verifier

    from receipts_common.bus import LocalEventBus
    from receipts_common.store import MemoryStore

    bus = bus or LocalEventBus()
    store = store or MemoryStore()
    match_id = events[0]["match_id"]
    timings: dict[str, float] = {}

    timings["stream_s"] = round(_stream(events, bus, speed, max_pace_seconds), 3)

    started = time.monotonic()
    stats = StatsRunner(
        bus, store, match_id=match_id, threshold_config=ThresholdConfig()
    )
    stats.run_until_idle(timeout=0)
    timings["stats_s"] = round(time.monotonic() - started, 3)

    snapshot_records = _records(bus, "snapshots", store)
    snapshots = [doc for doc in snapshot_records if doc.get("type") != "threshold"]
    notices = [doc for doc in snapshot_records if doc.get("type") == "threshold"]

    profiles = demo_profiles(events)
    for profile in profiles:
        store.append("profiles", profile)

    started = time.monotonic()
    verifier = Verifier(events=events, claims=[], snapshots=snapshots)
    adapter = RealVerifierAdapter(verifier)
    pipeline = AgentPipeline(store, bus, adapter, ids=ClaimIdAllocator())

    def whole_match_snapshot(as_of_seq: int) -> dict:
        """Compute the state's snapshot from the stats service, then publish it.

        The stats runner only emits standing snapshots on its schedule and at
        period boundaries, so a mid-match cut has none at the cut. The service
        computes and validates one on demand (dedupe keeps the id stable); the
        exported run needs it on the stream because the state cites it by id.
        """
        snapshot = stats.service.whole_match_snapshot(match_id, as_of_seq)
        if not _published(
            bus, "snapshots", lambda doc: doc.get("snapshot_id") == snapshot["snapshot_id"]
        ):
            bus.publish("snapshots", match_id, snapshot)
        return snapshot

    agents_run = pipeline.run(
        events,
        snapshots,
        threshold_notices=notices,
        languages=(),
        build_recap=True,
        whole_match_snapshot=whole_match_snapshot,
    )
    if agents_run.state is not None:
        state = agents_run.state
        if not _published(
            bus, "matchstate", lambda doc: doc.get("as_of_seq") == state["as_of_seq"]
        ):
            bus.publish("matchstate", match_id, state)
        store.append("matchstate", state)
    if agents_run.recap is not None:
        recap = agents_run.recap
        if not _published(bus, "recaps", lambda doc: doc.get("recap_id") == recap["recap_id"]):
            bus.publish("recaps", match_id, recap)
        store.append("recaps", recap)
    timings["agents_s"] = round(time.monotonic() - started, 3)

    started = time.monotonic()
    overlay_bus = NoticeFilteringBus(
        bus, lambda document: document.get("type") == "threshold"
    )
    overlay = OverlayRunner(bus=overlay_bus, store=store, clock=WallClock())
    overlay_result = overlay.run_until_idle()
    timings["overlay_s"] = round(time.monotonic() - started, 3)

    return {
        "bus": bus,
        "store": store,
        "profiles": profiles,
        "snapshots": snapshots,
        "notices": notices,
        "overlay_result": overlay_result,
        "overlay_dead_letters": list(overlay.dead_letters),
        "verifier_pending": list(adapter.pending),
        "agents_run": agents_run,
        "timings": timings,
    }


# ---------------------------------------------------------------------- export
def export_run(out_dir: Path, result: dict[str, Any], *, options: dict[str, Any]) -> dict:
    """Write every topic as JSONL plus profiles, metrics and a run summary."""
    bus, store = result["bus"], result["store"]
    topics: dict[str, list[dict]] = {
        "events": _records(bus, "events", store),
        "snapshots": [d for d in _records(bus, "snapshots", store) if d.get("type") != "threshold"],
        "notices": [d for d in _records(bus, "snapshots", store) if d.get("type") == "threshold"],
        "claims": _records(bus, "claims", store),
        "verdicts": _records(bus, "verdicts", store),
        "overlays": _records(bus, "overlays", store),
        "matchstate": _records(bus, "matchstate", store),
        "recaps": _records(bus, "recaps", store),
    }
    # The store is the audit record; merge documents that were stored but not
    # (yet) published, preserving append order and keeping one copy per id.
    stored_keys = {
        "events": lambda d: d["event_id"],
        "snapshots": lambda d: d["snapshot_id"],
        "claims": lambda d: d["claim_id"],
        "verdicts": lambda d: d["verdict_id"],
        "overlays": lambda d: d["overlay_id"],
        "matchstate": lambda d: d["as_of_seq"],
        "recaps": lambda d: d["recap_id"],
    }
    for topic, key in stored_keys.items():
        existing = {key(document) for document in topics[topic]}
        for document in store.list_documents(topic):
            if key(document) not in existing:
                topics[topic].append(document)
                existing.add(key(document))
    # Claims are revisions of one id: keep the latest revision only.
    topics["claims"] = _unique(topics["claims"], lambda d: d["claim_id"])
    topics["verdicts"] = _unique(topics["verdicts"], lambda d: d["verdict_id"])
    topics["overlays"] = _unique(topics["overlays"], lambda d: d["overlay_id"])
    topics["matchstate"] = _unique(topics["matchstate"], lambda d: d["as_of_seq"])
    topics["recaps"] = _unique(topics["recaps"], lambda d: d["recap_id"])
    topics["events"] = _unique(topics["events"], lambda d: d["event_id"])
    topics["snapshots"] = _unique(topics["snapshots"], lambda d: d["snapshot_id"])
    topics["notices"] = _unique(
        topics["notices"], lambda d: (d.get("snapshot_id"), d.get("metric"))
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    for topic, documents in topics.items():
        _write_jsonl(out_dir / f"{topic}.jsonl", documents)
    _write_json(out_dir / "profiles.json", result["profiles"])

    dead_letters = [
        {
            "topic": record.topic,
            "key": record.key,
            "offset": record.offset,
            "errors": list(record.errors),
            "doc": record.doc,
        }
        for record in result["overlay_dead_letters"]
    ]
    _write_jsonl(out_dir / "dead_letters.jsonl", dead_letters)

    overlay_result = result["overlay_result"]
    metrics = overlay_result.metrics.as_dict() if overlay_result else {}
    _write_json(out_dir / "overlay_metrics.json", metrics)

    agents_run = result["agents_run"]
    summary = {
        "match_id": topics["events"][0]["match_id"] if topics["events"] else None,
        "options": options,
        "counts": {topic: len(documents) for topic, documents in topics.items()},
        "timings_s": result["timings"],
        "agents": {
            "claims": len(agents_run.claims),
            "verdicts": len(agents_run.verdicts),
            "abandoned": [
                {
                    "claim_id": item.claim_id,
                    "reason": item.reason,
                    "attempts": item.attempts,
                    "failure_codes": item.failure_codes,
                }
                for item in agents_run.abandonments
            ],
            "pending": agents_run.pending,
        },
        "verifier_pending": result["verifier_pending"],
        "dead_letters": len(dead_letters),
        "overlay": {
            "overlays": len(overlay_result.overlays) if overlay_result else 0,
            "unverified_shown": metrics.get("shown_unverified_claims", 0),
            "density_omitted": metrics.get("density_omitted", 0),
        },
        "wall_clock": {"finished_at": _utc_now()},
    }
    _write_json(out_dir / "run.json", summary)
    return summary


def _records(bus, topic: str, store=None) -> list[dict]:
    """A topic's documents from the bus log, or from the store when the bus has no log."""
    records = getattr(bus, "records", None)
    if callable(records):
        return [record.doc for record in records(topic)]
    if store is not None:
        return store.list_documents(topic)
    return []


def _published(bus, topic: str, predicate) -> bool:
    """Whether the bus log (when it has one) already carries a matching document."""
    records = getattr(bus, "records", None)
    if not callable(records):
        return False
    return any(predicate(record.doc) for record in records(topic))


# ---------------------------------------------------------------------- faults
def run_faults(out_dir: Path) -> dict[str, Any]:
    """Reuse the agents lane's fault harness: judge down, timeout, crash restart."""
    from agents import acceptance

    workdir = out_dir / "faults-work"
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    summary = {
        "judge_down": acceptance.judge_down(workdir),
        "model_timeout": acceptance.model_timeout(workdir),
        "crash_restart": acceptance.crash_restart(workdir),
    }
    _write_json(out_dir / "faults.json", summary)
    return summary


# ---------------------------------------------------------------------- serving
class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        return


def _wait_healthy(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:  # noqa: S310 - localhost
                if response.status == 200:
                    return
        except (urllib.error.URLError, OSError) as exc:
            last = exc
            time.sleep(0.2)
    raise RuntimeError(f"service at {url} did not become healthy: {last}")


def _auto_serve_seconds() -> float | None:
    return None if sys.stdout.isatty() else 5.0


def serve_web(
    *,
    api_port: int = 8000,
    web_port: int = 5173,
    seconds: float | None = 5.0,
    open_browser: bool = False,
    fixture_dir: Path = FIXTURE_DIR,
) -> None:
    """Serve the API and the built web app, wait, then shut both down."""
    if not WEB_DIST.is_dir():
        raise SystemExit(
            f"web build {WEB_DIST} is missing; run `cd apps/web && pnpm build` first"
        )
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    api_src = str(ROOT / "services" / "api" / "src")
    env["PYTHONPATH"] = api_src + (":" + existing if existing else "")
    env.setdefault("RECEIPTS_DEMO_MODE", "1")
    log_path = ROOT / "out" / "demo" / "api.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
            "--log-level",
            "warning",
        ],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    handler = lambda *args, **kwargs: _QuietHandler(  # noqa: E731
        *args, directory=str(WEB_DIST), **kwargs
    )
    httpd = ThreadingHTTPServer(("127.0.0.1", web_port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        _wait_healthy(f"http://127.0.0.1:{api_port}/healthz")
        print(f"demo: api  http://127.0.0.1:{api_port} (fixtures: {fixture_dir})")
        print(f"demo: web  http://127.0.0.1:{web_port}")
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{web_port}")
        if seconds is None:
            print("demo: serving until interrupted (Ctrl-C)")
            try:
                while True:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
        else:
            time.sleep(seconds)
    finally:
        httpd.shutdown()
        httpd.server_close()
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        log.close()


# ---------------------------------------------------------------------- cloud
def run_cloud(options: DemoOptions) -> int:
    """Run the same pipeline against the Azure bus and store from configuration."""
    from receipts_common.config import load_settings

    settings = load_settings()
    if settings.mode != "azure":
        print(
            "demo: --cloud needs MODE=azure plus EVENTHUB_NAMESPACE, POSTGRES_HOST and "
            "POSTGRES_DATABASE (see infra/README.md); nothing was started",
            file=sys.stderr,
        )
        return 2
    missing = [
        name
        for name, value in (
            ("EVENTHUB_NAMESPACE", settings.eventhub_namespace),
            ("POSTGRES_HOST", settings.postgres_host),
            ("POSTGRES_DATABASE", settings.postgres_database),
        )
        if not value
    ]
    if missing:
        print(f"demo: --cloud is missing {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        from receipts_common.bus.eventhubs import EventHubsBus
        from receipts_common.store.postgres import PostgresStore
    except ImportError as exc:  # pragma: no cover - needs the azure extra
        print(f"demo: --cloud needs the azure dependencies: {exc}", file=sys.stderr)
        return 2
    if settings.llm_mode == "live":
        # No live model provider is wired in this build; fail closed before
        # touching the cloud rather than starting a run that cannot finish.
        print(
            "demo: LLM_MODE=live needs a live completion provider; this build ships "
            "replay/record cassettes only. Set LLM_MODE=replay and CASSETTE_DIR.",
            file=sys.stderr,
        )
        return 2
    bus = EventHubsBus(
        settings.eventhub_namespace,
        checkpoint_account_url=settings.checkpoint_storage_account_url or None,
    )
    store = PostgresStore(settings.postgres_host, settings.postgres_database)
    events = load_events(options.minutes, options.cut)
    result = run_pipeline(
        events,
        speed=options.speed,
        max_pace_seconds=options.max_pace_seconds,
        bus=bus,
        store=store,
    )
    export_run(options.out, result, options=_options_dict(options))
    from check_run import check_run  # noqa: PLC0415 - sibling script

    report = check_run(options.out, require_reviewed=True, write=True)
    if options.serve:
        serve_web(
            api_port=options.api_port,
            web_port=options.web_port,
            seconds=options.serve_seconds,
            open_browser=options.open_browser,
        )
    return 0 if report["ok"] else 1


# ---------------------------------------------------------------------- options
@dataclass(slots=True)
class DemoOptions:
    minutes: int = 20
    speed: float = 20.0
    out: Path = ROOT / "out" / "demo" / "run"
    cut: Path = DEMO_CUT
    max_pace_seconds: float = 120.0
    twice: bool = False
    faults: bool = False
    serve: bool = True
    serve_seconds: float | None = 5.0
    api_port: int = 8000
    web_port: int = 5173
    open_browser: bool = False
    verbose: bool = False


def _options_dict(options: DemoOptions) -> dict[str, Any]:
    cut = options.cut
    cut_label = str(cut.relative_to(ROOT)) if cut.is_relative_to(ROOT) else str(cut)
    return {
        "minutes": options.minutes,
        "speed": options.speed,
        "cut": cut_label,
        "max_pace_seconds": options.max_pace_seconds,
        "twice": options.twice,
        "faults": options.faults,
    }


def run_local(options: DemoOptions) -> int:
    """One or two local runs, exported and checked; returns an exit code."""
    if not options.verbose:
        _quiet_telemetry()
    events = load_events(options.minutes, options.cut)
    targets = (
        [options.out / "a", options.out / "b"] if options.twice else [options.out]
    )
    for target in targets:
        if target.exists():
            shutil.rmtree(target)
        started = time.monotonic()
        result = run_pipeline(
            events,
            speed=options.speed,
            max_pace_seconds=options.max_pace_seconds,
        )
        summary = export_run(target, result, options=_options_dict(options))
        summary["elapsed_s"] = round(time.monotonic() - started, 3)
        _write_json(target / "run.json", summary)
        print(
            "demo: run {}: {} events, {} claims, {} verdicts, {} overlays in {:.1f}s".format(
                target.name,
                summary["counts"]["events"],
                summary["counts"]["claims"],
                summary["counts"]["verdicts"],
                summary["counts"]["overlays"],
                summary["elapsed_s"],
            )
        )
    exit_code = 0
    if options.twice:
        from check_run import compare_runs  # noqa: PLC0415

        comparison = compare_runs(targets[0], targets[1])
        _write_json(options.out / "determinism.json", comparison)
        print(
            "demo: determinism:",
            "PASS (identical apart from wall-clock fields)"
            if comparison["identical"]
            else f"FAIL ({len(comparison['differences'])} differences)",
        )
        exit_code = 0 if comparison["identical"] else 1

    report_dir = targets[0]
    if options.faults:
        faults = run_faults(report_dir)
        print(f"demo: fault injection: {', '.join(sorted(faults))} -> {report_dir / 'faults.json'}")

    from check_run import check_run  # noqa: PLC0415

    report = check_run(report_dir, require_reviewed=True, write=True)
    print(
        "demo: check_run:",
        "PASS" if report["ok"] else "FAIL",
        f"(invalid={report['invalid_documents']}, semantic={len(report['semantic_errors'])}, "
        f"unverified_shown={report['unverified_shown']}, dead_letters={report['dead_letters']})",
    )
    exit_code = exit_code or (0 if report["ok"] else 1)

    if options.serve:
        serve_web(
            api_port=options.api_port,
            web_port=options.web_port,
            seconds=options.serve_seconds,
            open_browser=options.open_browser,
        )
    return exit_code


# ---------------------------------------------------------------------- cli
def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="demo", description=__doc__)
    parser.add_argument("--local", action="store_true", help="run fully offline (default)")
    parser.add_argument("--cloud", action="store_true", help="run against Azure from config")
    parser.add_argument("--minutes", type=int, default=20, help="match minutes to stream")
    parser.add_argument(
        "--speed", type=float, default=20.0, help="stream speed multiplier; 0 is unpaced"
    )
    parser.add_argument("--cut", type=Path, default=DEMO_CUT, help="event stream to replay")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "demo" / "run")
    parser.add_argument(
        "--max-pace-seconds",
        type=float,
        default=120.0,
        help="cap on stream pacing wall time (speed is raised beyond it)",
    )
    parser.add_argument("--twice", action="store_true", help="run twice and compare")
    parser.add_argument("--faults", action="store_true", help="run the fault-injection harness")
    parser.add_argument(
        "--serve-seconds",
        type=float,
        default=None,
        help="serve api/web for N seconds (default: 5 when not a terminal, else until Ctrl-C)",
    )
    parser.add_argument("--no-serve", action="store_true", help="do not serve api/web")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5173)
    parser.add_argument("--open", action="store_true", help="open the browser")
    parser.add_argument("--verbose", action="store_true", help="keep telemetry spans on stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.local and args.cloud:
        print("demo: choose --local or --cloud, not both", file=sys.stderr)
        return 2
    serve_seconds = args.serve_seconds
    if serve_seconds is None:
        serve_seconds = _auto_serve_seconds()
    options = DemoOptions(
        minutes=args.minutes,
        speed=args.speed,
        out=args.out,
        cut=args.cut,
        max_pace_seconds=args.max_pace_seconds,
        twice=args.twice,
        faults=args.faults,
        serve=not args.no_serve,
        serve_seconds=serve_seconds,
        api_port=args.api_port,
        web_port=args.web_port,
        open_browser=args.open,
        verbose=args.verbose,
    )
    try:
        if args.cloud:
            return run_cloud(options)
        return run_local(options)
    except KeyboardInterrupt:
        print("demo: interrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - one clear line instead of a traceback
        if args.verbose:
            raise
        print(f"demo: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

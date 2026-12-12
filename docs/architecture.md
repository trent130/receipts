# Receipts architecture

Receipts is an AI match-intelligence engine for the Microsoft x Premier League
"Inside the Game" hackathon. It ingests a synthetic football match, computes
statistics, writes claims, verifies every claim, compiles broadcast overlays and
serves a replay UI. Every claim, overlay and translation carries its evidence and a
measured faithfulness record.

The data is synthetic and football-realistic. The generator is a deliverable, not
scaffolding: no real match, player or club data is bundled.

## The five-stage pipeline

The stage names are used in code, the README and the demo:

| Stage | Responsibility | Services | Contract out |
|---|---|---|---|
| Ingest | synthetic events and tracking frames stream in | `services/generator` | `event` |
| Interpret | deterministic stats engine plus the Analyst agent | `services/stats`, `services/agents` | `snapshot`, `claim` |
| Explain | the Narrator writes why it matters; the Verifier proves it | `services/agents`, `services/verifier` | `claim`, `verdict` |
| Render | the overlay compiler resolves a timed, collision-aware timeline | `services/overlay` | `overlay` |
| Personalize | profiles, language, density; recap | `services/agents`, `services/api`, `apps/web` | `profile`, `match-state`, `recap` |

## Runtime data flow

```
generator ─event→ stats ─snapshot→ agents ─claim→ verifier ─verdict→ agents
                        └──matchstate→ agents (recap)      claim(verified) ─→ overlay ─overlay→ api ─SSE→ web
                                                                                     ▲
                                                                       profiles ─────┘
```

All exchange is through the foundation's `EventBus` and `Store` interfaces. Services
never import each other; they read upstream documents only through validating readers.

Bus topics: `events`, `snapshots`, `notices`, `claims`, `verdicts`, `overlays`,
`matchstate`, `recaps`. The bus key is the `match_id`, so one match's documents keep
their publish order.

## Components

| Component | Path | Role |
|---|---|---|
| Contracts | `contracts/` | Frozen JSON Schemas, `validate.py` (schema + semantic checks), `stats_ref.py` (the reference metric formulas), examples and the 265-case suite |
| Foundation | `services/common` | Config, ids, validating I/O, in-process bus, in-memory store, cassette LLM client, telemetry |
| Generator | `services/generator` | Seeded synthetic match, tracking frames, xG, realism report, paced streaming, the demo seed |
| Stats engine | `services/stats` | Snapshots, threshold notices, match state, restart recovery |
| Verifier | `services/verifier` | Deterministic checks (evidence, as-of, support, recomputation, causality, rendering), judge boundary, verdicts |
| Agents | `services/agents` | Rules and Insight Analysts, Narrator, Translator, Recap Editor, workflow with rewrite loop and recovery |
| Overlay compiler | `services/overlay` | Four overlay kinds, priority, slot resolver, latency stamping |
| Eval harness | `services/evals` | Corruption operators, set builder, harness, metrics, report |
| API | `services/api` | FastAPI fixture-mode REST/SSE views, replay control, demo injection |
| Web app | `apps/web` | React replay UI: pitch, timeline, overlays, evidence chips, profiles, HUDs |
| Infrastructure | `infra/` | Bicep + azd for Container Apps, Event Hubs, Postgres, Foundry, monitoring |
| Integration | `scripts/`, `make/lane-integration.mk` | End-to-end orchestration, invariant checker, report generator |

## Contracts and validation

`contracts/validate.py` is the source of truth. Every document is validated against
its JSON Schema and then the whole set is checked semantically: event stream order and
metadata, claim evidence/windows/rendering, verdict ownership and failure codes,
overlay capacity and the verified-only gate, snapshot provenance, profile roster
references, match state consistency and recap eligibility.

Rules enforced everywhere:

1. **Validate at every boundary.** Writers call the matching `validate_*`; readers
   route invalid documents to a dead-letter record instead of processing them.
2. **Fail closed.** A claim without a verified latest verdict is never shown, recapped
   or used as evidence. A check that cannot run emits no verdict.
3. **Append-only audit.** Claims, verdicts, snapshots and overlays are never updated
   or deleted; a claim revision may only append renderings.
4. **Determinism.** Same seed and inputs give the same documents; only wall-clock
   fields (event `emitted_at`, overlay `latency`, verdict `latency_ms`) vary.
5. **Local equals cloud.** In-process/in-memory implementations run the whole system;
   Azure Event Hubs and Postgres are selected by configuration only.

## Integration orchestration

`scripts/demo.py` runs the merged services in one process in local mode:

1. The demo cut (`tests/golden/demo-20min.jsonl`, or a generated match for a longer
   run) is published through `generator.streaming.stream_events`, which stamps
   `emitted_at` and paces at the requested speed.
2. `StatsRunner` consumes `events` and publishes `snapshots` and `matchstate` (and
   threshold notices on `notices`), writing them to the store as it goes.
3. The agents pipeline runs the Rules Analyst, and every claim goes through the
   **merged Verifier** (adapted to the workflow's interface) and the workflow's
   rewrite loop. No model is called on this path.
4. `OverlayRunner` drains events, snapshots, notices, claims and verdicts and
   compiles the profile streams.
5. Every topic is exported as JSONL; `scripts/check_run.py` validates it; and the API
   plus the built web app are served unless `--no-serve` is given.

`scripts/check_run.py` re-validates the exported run independently: schema checks per
document, `validate_all` with every semantic check and `--require-reviewed`, the
zero-unverified-shown count, dead letters, and a two-run determinism diff that strips
only the wall-clock fields.

`scripts/report.py` joins the checked run, overlay latency metrics, determinism,
fault injection, `docs/data-validation.md` and `docs/eval-report.md` into
`docs/REPORT.md`. Numbers are generated, never typed.

## Modes

- **Local (default):** `LocalEventBus` + `MemoryStore`, replay cassettes, no network.
  This is the demo, CI and recording fallback.
- **Azure:** `EventHubsBus` + `PostgresStore` + Application Insights telemetry, chosen
  by `MODE=azure` and the endpoints in `receipts_common.config`. `make demo-live`
  needs a configured environment; without one it says what is missing and exits 2.

## Status and limits

The integration run is a batch replay, not a live streaming deployment: the overlay
compiler runs after the stream, so its wall-clock latency includes the batch wait.
`matchstate`/`recaps` are empty on the 20-minute cut (no period boundary). The API
serves the frozen example world for the web replay because it has no live bus host.
These limits and the cross-lane defects found while integrating are in
`docs/contract-issues.md`.

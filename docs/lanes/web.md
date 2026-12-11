# Lane web (spec 08): web app + API

Branch `lane/08-web-app`. Owns `apps/web/`, `services/api/` and `make/lane-web.mk`.

## What was built

**`services/api` (FastAPI, fixture mode).** Loads `contracts/examples/valid`, validates
every document at the boundary with `validate_document`, cross-checks the whole example
run with `validate_all`, and refuses to start on a broken fixture. It serves:

- `GET /health`, `/matches`, `/matches/{id}/events`, `/claims`, `/claims/{claim_id}`, `/verdicts`, `/state`, `/recap`, `/overlays`, `/hud`
- `GET/POST /replay` (play, pause, speed 1/5/20/60, seek) over a deterministic replay clock with an injectable time source
- `GET/POST /profiles` (select-or-create, validated against the profile contract and the match roster)
- SSE `GET /stream/events`, `/stream/overlays`, `/stream/state` with resume (`since_seq`, `since_ms`, `Last-Event-ID`) and a bounded `limit` for deterministic tests
- `GET /demo/claims`, `/demo/operators`, `POST /demo/inject`, `/demo/injections`

Fail-closed policy lives in `services/api/src/api/views.py`: only a verified *latest*
verdict makes a claim usable, dropped overlays are never served, shown overlays never
cite superseded claims, recap sections are rebuilt only from cited claim renderings, and
non-English text that a human has not reviewed is hidden in demo mode (flagged
otherwise). Every projected document is re-validated against the contracts.

**`apps/web` (React + TypeScript + Vite + Zustand).** Components:
`PitchCanvas` (SVG pitch, interpolated tracking positions, cited-event highlights,
text alternative), `OverlayLayer` (four overlay kinds, slot capacities, player tags
following frames, non-zero-sum momentum bars), `EvidenceChip`, `ClaimPanel` (assertion
in words, evidence, verdict checks, verifier version, recomputed value, lineage,
rewrite history), `ProfileBar`, `RecapView`, `TransparencyHud`, `LatencyHud`,
`DemoControls`, `Scoreboard`, `ReplayControls`. `useClock` interpolates between server
clock events. Types are generated from the schemas by `scripts/gen-types.mjs`
(`pnpm gen:types`, checked by `pnpm check:types`); `ajv` 2020 validates every incoming
document in development and violations surface in the HUD.

## Requirement coverage

| Req | Where | Tests |
|---|---|---|
| 1.1 | `PitchCanvas`, `lib/tracking.ts` | `tracking.test.ts`, `PitchCanvas.test.tsx` |
| 1.2 | `useClock`, `ReplayControls`, API `/replay`, SSE resume | `clock.test.ts`, `ReplayControls.test.tsx`, `test_replay.py`, `test_streams.py`, `client.test.ts` |
| 1.3 | `Scoreboard` | `Scoreboard.test.tsx` |
| 2.1 | `OverlayLayer` renders payload only | `OverlayLayer.test.tsx` |
| 2.2 | `selectActiveOverlays` slot capacities | `selectors.test.ts`, `OverlayLayer.test.tsx` |
| 2.3 | player tag follows frame positions | `OverlayLayer.test.tsx` |
| 2.4 | two independent momentum bars | `OverlayLayer.test.tsx` |
| 3.1 | `EvidenceChip` with claim and event ids | `OverlayLayer.test.tsx`, `RecapView.test.tsx` |
| 3.2 | chip → `ClaimPanel`, pitch highlights | `App.test.tsx`, `PitchCanvas.test.tsx` |
| 3.3 | verdict, verifier version, recomputed value | `ClaimPanel.test.tsx`, `test_endpoints.py` |
| 4.1 | `ProfileBar` → profile select/create | `ProfileBar.test.tsx`, `test_endpoints.py` |
| 4.2 | resubscribe overlay stream, no match restart | `App.test.tsx`, `e2e/demo.spec.ts` |
| 4.3 | review marker, demo-mode hiding | `OverlayLayer.test.tsx`, `test_overlays.py`, `views.py` |
| 5.1 | `RecapView` with chips | `RecapView.test.tsx` |
| 6.1 | `TransparencyHud`, zero-unverified indicator | `Huds.test.tsx`, `selectors.test.ts` |
| 6.2 | `LatencyHud` percentiles + stages + client time | `Huds.test.tsx`, `selectors.test.ts` |
| 7.1 | `DemoControls` + `/demo/inject` | `DemoControls.test.tsx`, `test_demo.py`, `e2e/demo.spec.ts` |
| 7.2 | injected claims never become overlays | `test_demo.py`, `App.test.tsx` |
| 8.1 | theme toggle, responsive CSS, keyboard, focus, pitch alternative | `App.test.tsx`, `PitchCanvas.test.tsx`, `ClaimPanel.test.tsx`, `ReplayControls.test.tsx` |
| 8.2 | `ajv` dev validation + HUD violations | `validation.test.ts`, `Huds.test.tsx`, `App.test.tsx` |

## How to run

```bash
make accept-web          # pytest services/api + type check + vitest + Playwright e2e
cd apps/web && pnpm dev  # UI on :5173
cd apps/web && PATH=../../.venv/bin:$PATH pnpm e2e
```

Measured on this worktree: contracts 265 passed; `services/api` 83 passed;
`apps/web` 94 unit/component tests passed across 15 files; 1 Playwright e2e passed
(Chrome channel, API + production preview started by the config). `make accept-web`
passes end to end.

## Decisions and known gaps

- The pitch is SVG (markings, players, ball) rather than canvas: same requirement,
  better accessibility and unit-testability.
- Profile projection in fixture mode happens in the API: it only *selects* a claim's
  existing rendering and re-validates the overlay; it never recomputes a number.
- The demo injection is synthetic and deterministic; its corrupted/rewritten claims
  are audit objects and are never compiled into overlays.
- Replay control is a local fixture replay clock. When the generator lane exposes its
  stream control endpoint, `services/api` should relay to it (recorded as CROSS-LANE
  in `.agent/QUESTIONS.md`).
- The Swahili renderings in the frozen fixtures are not human reviewed; demo mode hides
  them, and the app shows an explicit marker outside demo mode. A human review is still
  required before any Swahili appears in the pitch video.
- No visual-regression screenshots; e2e covers behaviour, not layout.

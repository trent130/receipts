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
- `POST /demo/start` (idempotent, validated `match_id`/`minutes`/`speed`; starts the replay),
  `POST /demo/stop`, `GET /demo/session`

Fail-closed policy lives in `services/api/src/api/views.py`: only a verified *latest*
verdict makes a claim usable, dropped overlays are never served, shown overlays never
cite superseded claims, recap sections are rebuilt only from cited claim renderings, and
non-English text that a human has not reviewed is hidden in demo mode (flagged
otherwise). Every projected document is re-validated against the contracts.

**`apps/web` (React + TypeScript + Vite + Zustand).** Components:
`PitchCanvas` (SVG pitch, interpolated tracking positions, cited-event highlights,
text alternative), `Timeline` (event track with cited events highlighted and seek),
`OverlayLayer` (four overlay kinds, slot capacities, player tags following frames,
non-zero-sum momentum bars that transition between successive values on persistent
nodes), `EvidenceChip`, `ClaimPanel` (assertion in words, evidence, verdict checks,
verifier version, recomputed value, lineage, rewrite history), `ProfileBar`,
`RecapView` (half-time/full-time tabs, chips), `TransparencyHud`, `LatencyHud`,
`DemoControls`, `Scoreboard`, `ReplayControls`. `useClock` interpolates between server
clock events. Types are generated from the schemas by `scripts/gen-types.mjs`
(`pnpm gen:types`, checked by `pnpm check:types`); `ajv` 2020 validates every incoming
document in development and violations surface in the HUD, including for the initial
bundle before a match is accepted.

## Requirement coverage

| Req | Where | Tests |
|---|---|---|
| 1.1 | `PitchCanvas`, `lib/tracking.ts` | `tracking.test.ts`, `PitchCanvas.test.tsx` |
| 1.2 | `useClock`, `ReplayControls`, API `/replay`, SSE resume | `clock.test.ts`, `ReplayControls.test.tsx`, `test_replay.py`, `test_streams.py`, `client.test.ts` |
| 1.3 | `Scoreboard`, `lib/clock.ts::periodAt` | `Scoreboard.test.tsx`, `clock.test.ts` |
| 2.1 | `OverlayLayer` renders payload only | `OverlayLayer.test.tsx` |
| 2.2 | `selectActiveOverlays` slot capacities | `selectors.test.ts`, `OverlayLayer.test.tsx` |
| 2.3 | player tag follows frame positions | `OverlayLayer.test.tsx` |
| 2.4 | independent momentum bars, animated between successive values | `OverlayLayer.test.tsx` |
| 3.1 | `EvidenceChip` with claim and event ids | `OverlayLayer.test.tsx` (lower third and stat card), `RecapView.test.tsx` |
| 3.2 | chip → `ClaimPanel`, pitch **and timeline** highlights | `App.test.tsx`, `PitchCanvas.test.tsx`, `Timeline.test.tsx`, `ClaimPanel.test.tsx` |
| 3.3 | verdict, verifier version, recomputed value | `ClaimPanel.test.tsx`, `test_endpoints.py` |
| 4.1 | `ProfileBar` → profile select/create | `ProfileBar.test.tsx`, `test_endpoints.py` |
| 4.2 | resubscribe overlay stream, no match restart | `App.test.tsx`, `e2e/demo.spec.ts` |
| 4.3 | review marker, demo-mode hiding | `OverlayLayer.test.tsx`, `test_overlays.py`, `views.py` |
| 5.1 | `RecapView` half-time/full-time tabs with chips | `RecapView.test.tsx`, `App.test.tsx`, `test_endpoints.py` |
| 6.1 | `TransparencyHud`, authoritative counters, zero-unverified indicator | `Huds.test.tsx`, `selectors.test.ts`, `App.test.tsx`, `review/hud-window.test.tsx` |
| 6.2 | `LatencyHud` percentiles + stages + client time | `Huds.test.tsx`, `selectors.test.ts`, `test_overlays.py`, `App.test.tsx` |
| 7.1 | `DemoControls` + `/demo/inject` | `DemoControls.test.tsx`, `test_demo.py`, `e2e/demo.spec.ts` |
| 7.2 | injected claims never become overlays | `test_demo.py`, `App.test.tsx` |
| 8.1 | theme toggle, responsive CSS, keyboard, focus, pitch alternative | `App.test.tsx`, `PitchCanvas.test.tsx`, `ClaimPanel.test.tsx`, `ReplayControls.test.tsx` |
| 8.2 | `ajv` dev validation + HUD violations (initial bundle included) | `validation.test.ts`, `Huds.test.tsx`, `App.test.tsx`, `review/validation-wiring.test.tsx` |

## How to run

```bash
make accept-web          # pytest services/api + type check + vitest + Playwright e2e
cd apps/web && pnpm dev  # UI on :5173
cd apps/web && PATH=../../.venv/bin:$PATH pnpm e2e
```

Measured on this worktree: contracts 265 passed; `services/api` 88 passed;
`apps/web` 109 unit/component tests passed across 18 files; 1 Playwright e2e passed
(API + production preview started by the config; system Chrome is used when present,
otherwise the bundled browser). `make accept-web` passes end to end.

## Review round 1 (fixes)

Independent lane review returned CHANGES_REQUESTED (`.agent/REVIEW-lane.md`). Fixed:

- **F1** added `Timeline` with cited-event highlighting and seek, wired from the same
  evidence ids as the pitch, with component tests.
- **F2** momentum rows are keyed by team id (never overlay id) and the fill carries the
  width transition inline, so successive momentum documents update the same DOM nodes;
  tested by asserting node identity and the new width.
- **F3** recap half-time/full-time tabs; the API path is exercised and a full-time
  document is rendered in the component and app tests (the frozen fixture only has
  half time, so the full-time request honestly shows an empty state).
- **F4** the authoritative API HUD is displayed; client counters over everything
  received can only raise `unverified_shown`, never lower it. The review test now feeds
  the accumulated history instead of the empty window (assertions unchanged).
- **F5** contract violations render in a standalone HUD even when the initial bundle is
  refused; the review test passes.
- **F6** period defaults to pre-match (0) and follows the latest period event.
- **F7** empty/metadata-less streams raise `FixtureError`.
- **F8** a client-supplied existing profile id with different preferences returns 409
  and never overwrites the seeded profile.
- **F9** booleans are rejected as seek/speed numbers.
- **F10** coverage table corrected above.
- **F11** API and web share the same half-up nearest-rank percentile formula, with a
  six-sample test on each side.
- **F12** recorded as intentional-but-conditional: the config prefers system Chrome
  when installed (the bundled Chromium revision may not match the Playwright version),
  and falls back to the bundled browser or `PLAYWRIGHT_CHANNEL`.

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

## Post-approval residuals (re-review round 2)

The independent re-review approved the lane (`.agent/REVIEW-lane.md`) with five
non-blocking minors:

- **R1 fixed.** The HUD now merges the authoritative API snapshot with the client's
  cumulative view (`mergeHudCounters`), so overlays delivered later over SSE raise
  `claims_shown`/`overlays_shown` instead of being hidden by a stale server value.
  App test drives a late SSE overlay and asserts the HUD moves from 2 to 3.
- **R2 fixed.** The unverified count and its id list are derived from the same merged
  set (the count is at least the id-list length), with a dedicated selector test.
- **R3 fixed.** Recap tabs control a real `role="tabpanel"` (`aria-controls` /
  `aria-labelledby`), and recap requests are sequenced so a slow earlier response can
  never overwrite the last click; the app test resolves two requests out of order.
- **R4 fixed.** Replay actions are serialized with a busy ref, so rapid timeline seeks
  cannot land out of order; the app test fires two actions and asserts one request.
- **R5 recorded.** The Playwright spec still depends on the stat-card window and its
  timings; on a very slow machine it could flake even though it runs in ~1 s here.

## End-to-end coverage (post-merge verification)

`e2e/demo.spec.ts` keeps the original demo flow (replay, injection loop, language
switch). `e2e/intelligence.spec.ts` adds the flows that landed after it:

- **Counter drill-down:** clicking a transparency counter lists the ids behind it,
  and clicking an id opens the evidence panel for that claim (verified and rejected).
- **Seek label follows the match clock:** after a seek, the slider value,
  `aria-valuetext` and label all agree with the scoreboard clock; a keyboard seek
  moves both clocks together.
- **Recap tabs:** half-time is selected and rendered on load; full-time shows the
  honest empty state because the frozen fixture only ships a half-time recap; switching
  back restores it without a reload.

The replay server is shared across the run, so each test resets it to a paused,
known position first. The UI does not expose the `/demo/start|stop|session`
lifecycle, so that remains covered by `services/api` tests only.

# Lane azure (spec 07): Azure deployment and operations

Worktree: `receipts-wt/azure`, branch `lane/07-azure-deploy`.
Implementer report, 2026-12-11. No subagent tool was available in this
session, so every review file is an honest self-review with
`verdict: PENDING-INDEPENDENT-REVIEW` - none claims an independent approval.

## What was built

| Task | Delivered | Commits |
|---|---|---|
| 1 Access | Recorded as human-gated; no cloud calls, no credentials requested | 89acf6a |
| 2 Bicep | `network`, `data`, `messaging`, `monitoring`, `ai`, `apps`, `containerApp` modules, `main.bicep`, `main.parameters.json`, workbook, offline structural checker + mutation tests | 6bf419e |
| 3 Roles/grants | Postgres audit migrations, append-only triggers, claim revision guard, INSERT/SELECT grants, grant policy checker, post-deploy script, Docker-backed proof | 16e4ded, b072e81, 5275238 |
| 4 Common impls | `bus/eventhubs.py`, `store/postgres.py`, conformance tests with fake SDK/connection and clean skips for live runs | 913f7a3 |
| 5 azd wiring | `infra/azure.yaml`, seven service Dockerfiles, nginx config, manifest checker, `accept-azure` target | 606a3bc |
| 6 Scaling/warm | KEDA Event Hubs scale rules by identity, scale-to-zero workers, warm API, pre-warm script + local HTTP tests | e5ec650 |
| 7 Tracing/dashboard/Foundry | Workbook deployed from JSON, AI roles and project endpoint, telemetry contract and cross-lane hand-offs documented | 32f4380 |
| 8 CI/CD | `.github/workflows/cd.yml` (tag/manual, OIDC, bicep build+lint, azd up, smoke), smoke test + fake-API tests | 5b28691 |
| 9 Cost/fallback | Budget alert, project tags, SKU policy checker, cost table, `azure-fallback` target | f045d7c |
| 10 Acceptance | `make accept-azure` = offline checks + Bicep build when available + smoke when opted in | in 606a3bc |

Ticked in `tasks.md`: **3** and **6** only. Every other task keeps its box
unchecked because its own verification needs Azure CLI/azd/credentials or a
cross-lane change; the work that can run offline is committed and listed here.

## Verification (commands run in this worktree)

```
make accept-azure
  bicep checks:    9 findings, 0 errors  (9 warnings: child resources without a tags property)
  grant checks:    0 findings, 0 errors
  manifest checks: 0 findings, 0 errors
  pytest infra/tests                  69 passed (includes the 5 lane-review tests)
  pytest services/common              37 passed, 2 skipped
  SKIP: az/bicep not installed ... ; SKIP: deployed smoke test ...

make contracts                        265 passed
pytest test_postgres_grants.py         8 passed against a real Docker postgres:16-alpine
ruff check (owned paths)              clean
```

Lane review round 1 (`.agent/REVIEW-lane.md`) returned 0 blockers, 7 majors and
6 minors. All 7 majors were fixed with tests (webUrl index, warm generator,
azd docker context, azd output-name casing, per-partition-safe Event Hubs
offsets, one consistent Postgres runtime role, surfaced consumer errors) and
all 6 minors were fixed or documented in that file. The fixes are pinned by the
reviewer's tests in `infra/tests/review/`. Round 2 closed the remaining F6
(POSTGRES_USER end to end, cross-file runtime-role check), R1 (scale-to-zero
policy both directions) and R2 (web-url checker test), and wired
`postdeploy.py` into CD before the smoke test.

The Docker Postgres test starts a container from the already-present
`postgres:16-alpine` image (it never pulls), applies the real migrations and
proves: the service role can INSERT/SELECT, cannot UPDATE/DELETE/TRUNCATE or
create tables, the catalog shows only SELECT/INSERT, the append-only trigger
also stops the migration identity, and the claim revision guard rejects base
changes, rendering rewrites and skipped revisions.

## Requirement coverage

Legend: **verified here** = a test that can run without Azure; **pending
deploy** = needs task 1 access; **cross-lane** = another lane owns the code.

- 1.1 `azd up` / `azd down --purge`: Bicep + `azure.yaml` + README; **pending deploy**.
- 1.2 all resources: every named resource exists in the modules; structural checker passes; **pending deploy**.
- 1.3 managed identity everywhere, no keys: identities + data-plane roles in `apps.bicep`, lazy `DefaultAzureCredential` in both Azure implementations, secret-literal scan; **verified here** (structure), **pending deploy** (live auth).
- 1.4 Postgres INSERT/SELECT only: migrations + grant checker + Docker proof; the runtime identity/role wiring is consistent (`receipts_app`); **verified here** (Entra login itself pending deploy).
- 2.1 Event Hubs with `match_id` partition key and consumer groups: `eventhubs.py`, `messaging.bicep`, fake-SDK conformance including multi-partition commits and terminal errors; **verified here** (adapter logic), **pending deploy** (real service).
- 2.2 lag scaling / scale to zero except API: scale rules in `containerApp.bicep`, scale-policy checker, pre-warm tests; **verified here** (configuration), **pending deploy** (behavior).
- 2.3 local/azure only through `MODE`: **cross-lane** - `config.py` currently accepts only `local` (foundation-owned).
- 3.1 Foundry deployments and traces: `ai.bicep`, AI roles, endpoint output, env vars; exporter code is **cross-lane** (telemetry.py); **pending deploy**.
- 3.2 eval harness Foundry mirror: **cross-lane** (evals lane) - endpoint and role provided.
- 4.1 workbook: `monitoring/workbook.json` covers all six metric groups; **verified here** (JSON + metric check), rendering **pending deploy**.
- 4.2 `/healthz`, `/metrics`, structured logs: **cross-lane** (api/web) - metric contract documented and consumed by the smoke test.
- 5.1 CI lint/tests/contracts/lock/bicep: `ci.yml` is not owned by this lane; `make azure-ci` provides the steps; **cross-lane**.
- 5.2 CD OIDC, manual/tag: `cd.yml` + manifest checker; **verified here** (static), not executed.
- 5.3 deploy smoke test: `smoke.py` + fake-API tests; **verified here** (logic), **pending deploy**.
- 6.1 budget alert + `project=receipts` tags: budget resource, tags, cost checker; **verified here** (structure).
- 6.2 smallest SKUs + cost note: SKU checker and `infra/README.md` cost table.
- 6.3 documented fallback: `infra/README.md` and `make azure-fallback`; the full `make demo` rehearsal is **cross-lane** (integration lane owns `scripts/demo.py`).

## Human-gated (task 1 and deployment)

- Subscription/tenant/region confirmation and model quota/availability for
  analyst, narrator, judge and translator deployments (parameters are ready in
  `infra/main.parameters.json`; the judge uses a stronger model than the
  narrator).
- Permission to create the Foundry project and role assignments.
- Entra administrator UPN for Postgres, or the operator identity used by
  `infra/scripts/postdeploy.py`.
- `budgetContactEmails` (the budget alert has no recipients until set).
- CD repository variables for the Postgres administrator. `POSTGRES_ADMIN_USER`
  must be the OIDC principal's identity (or an existing Postgres admin):
  `postdeploy.py` gets its token from the logged-in `az` session, so a different
  user cannot connect. The README's "leave both empty" path still requires an
  out-of-band administrator (for example `az postgres flexible-server ad-admin
  create`) before the bootstrap step can run.
- A machine with `az`/`azd` to run `az bicep build`, `azd up`, the deployed
  conformance suite and the CD smoke test. None of these were attempted here.

## Cross-lane requests (also in `.agent/QUESTIONS.md`)

1. foundation: `MODE` must accept `azure` plus the cloud settings; migration
   SQL as package data; optional Azure dependency extras; Azure Monitor
   exporter in `telemetry.py`; wire `make azure-ci` into `ci.yml`.
2. api/web: `/healthz`, `/metrics` and the documented `receipts_*` metrics;
   `/demo/start` used by the smoke test.
3. evals: consume `FOUNDRY_PROJECT_ENDPOINT` for the best-effort mirror.
4. integration: `scripts/demo.py` so the offline fallback can be rehearsed.

## Cross-lane status (foundation response, 2026-12-12)

Closed on `main` by the foundation lane: `config.py` accepts `MODE=azure` plus
`EVENTHUB_NAMESPACE`, `CHECKPOINT_STORAGE_ACCOUNT_URL`, `POSTGRES_HOST`,
`POSTGRES_DATABASE`, `KEYVAULT_URI` and `FOUNDRY_PROJECT_ENDPOINT` (unknown modes
still fail closed); the root `pyproject.toml` ships
`receipts_common/store/migrations/*.sql` as package data and defines an `azure`
extra (Event Hubs, checkpoint store, storage blob, identity, psycopg[binary],
Azure Monitor exporter); `telemetry.py` supports
`TELEMETRY_EXPORTER=azure_monitor` with `DefaultAzureCredential` reading
`APPLICATIONINSIGHTS_RESOURCE_ID` (lazy import, clear error without the
dependency); `ci.yml` runs `make azure-ci` as an `azure` job; and the bus now
reserves a `notices` topic.

Still with other lanes: `services/api` `/demo/start` (the smoke test posts it)
and per-topic runtime counters (web), the evals uploader that consumes
`FOUNDRY_PROJECT_ENDPOINT` (evals), and adopting the `notices` topic in the stats
runner, overlay compiler and Event Hubs hubs (stats/overlay/azure).

## Known gaps / risks

- Event Hubs checkpointing and KEDA identity metadata are written to the
  documented SDK patterns but have not run against the real service.
- Event Hubs, Key Vault and Storage keep public network access (Entra-only,
  no keys). Private endpoints are the hardening path; the network module
  already reserves a subnet.
- Container images cannot be built here (no base images, no network).
- The `administrators` Bicep child resource is only deployed when a UPN is
  supplied; otherwise the post-deploy script configures the admin.

## Lane review outcome

APPROVE by the independent lane reviewer (round 3): 0 open blockers, 0 open
majors, 0 open minors for the offline scope. The review found and this lane
fixed 7 majors, 6 minors (round 1), F6/R1/R2 (round 2) and R3/R4 (round 3); the
reviewer's tests in `infra/tests/review/` pin the fixes. The lane is approved
for the offline scope. Everything that needs Azure - task 1 access/quota/region,
`az bicep build`/`lint`, `azd up`/`azd down --purge`, deployed Event Hubs and
Postgres conformance, the CD smoke test, workbook rendering and real cost -
remains human-gated and is not claimed as verified.

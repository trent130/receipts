# Receipts Azure deployment (spec 07)

Infrastructure as code for the hosted Receipts demo: Container Apps, Event
Hubs, Postgres, Key Vault, Application Insights, a container registry and a
Foundry project. Everything is Bicep, deployed with `azd`.

## What gets deployed

```
vnet (container apps subnet, Postgres delegated subnet, private-endpoints subnet)
├── Container Apps environment ── api, web, generator, stats, verifier, agents, overlay
├── Event Hubs (Standard) ─────── events, snapshots, notices, claims, verdicts,
│                                 overlays, matchstate, recaps, deadletter
├── Postgres flexible server ──── Entra-only auth, VNet integrated, database receipts
├── Key Vault ─────────────────── RBAC authorization, soft delete
├── Storage account ──────────── Event Hubs consumer-group checkpoints (no shared keys)
├── Log Analytics + App Insights + operations workbook
├── Foundry (Azure AI Services) ── project, analyst/narrator/judge/translator deployments
└── Consumption budget ─────────── 80% actual-spend alert
```

Every taggable resource carries `project=receipts` (plus `environment`); child
entities whose ARM type has no tags property (hub entities, consumer groups,
databases, blob containers, subnets, model deployments) cannot carry them and are
listed by `check_bicep.py` as warnings only. All container apps share one
user-assigned managed identity (`id-<prefix>-app`). Role assignments are
data-plane only: Event Hubs sender/receiver, Key Vault Secrets User, Storage Blob
Data Contributor, AcrPull, Monitoring Metrics Publisher, Azure AI Developer and
Cognitive Services OpenAI User. There are no keys, connection strings or
passwords in app settings.

The Postgres runtime role is `receipts_app`. The post-deploy script maps that
role name to the app identity's object id with
`pgaadauth_create_principal_with_oid`, so the identity that logs in is exactly the
role that 002_grants.sql grants SELECT/INSERT to.

## Commands

Run from this directory (`infra/`):

```bash
azd up                     # provision + deploy every service
azd provision              # infrastructure only
azd deploy api             # one service
azd down --purge           # remove everything and purge Key Vault
```

After `azd provision` (database bootstrap, once per environment):

```bash
python scripts/postdeploy.py \
  --host "$(azd env get-value postgresHost)" \
  --admin-user you@example.com \
  --service-identity receipts_app \
  --service-object-id "$(azd env get-value appIdentityPrincipalId)"
```

Before recording:

```bash
python scripts/prewarm.py --base-url "$(azd env get-value apiBaseUrl)"
```

Smoke test (also run by CD):

```bash
python scripts/smoke.py --base-url "$(azd env get-value apiBaseUrl)"
```

Hello-world slice to prove the path early (API + web + one hub): set
`helloWorld` to `true` in `main.parameters.json` (or deploy with
`--parameters helloWorld=true`), then `azd up`.

## Human-gated (task 1)

Confirm before the first deploy and record the result here:

- [ ] subscription id, tenant id and region
- [ ] model quota and availability for the four deployments (edit
      `main.parameters.json`; a stronger model for the judge than the narrator)
- [ ] permission to create a Foundry project and role assignments
- [ ] Entra administrator UPN **and object id** for Postgres (or leave both
      empty and let the post-deploy script register the operator)
- [ ] CD repository variables `POSTGRES_ADMIN_PRINCIPAL_NAME`,
      `POSTGRES_ADMIN_OBJECT_ID`, `POSTGRES_ADMIN_PRINCIPAL_TYPE` and
      `POSTGRES_ADMIN_USER`: CD creates the administrator entry and then runs
      `scripts/postdeploy.py` before the smoke test. Without them the bootstrap
      step fails closed and the smoke test would hit an empty schema.

## Topics and consumer groups

| Topic | Consumers |
|---|---|
| events | stats, api |
| snapshots | agents, overlay |
| notices | overlay |
| claims | verifier, agents, overlay |
| verdicts | agents, overlay |
| overlays | api |
| matchstate | agents, api |
| recaps | api |
| deadletter | operators |

Partition key is `match_id`, so one match stays ordered on one partition.

## Telemetry contract

Services emit these Application Insights custom metrics (owner: the service
that produces each one). The workbook queries them by name.

| Metric | Labels | Meaning |
|---|---|---|
| `receipts_documents_published_total` | topic | documents written to a bus topic |
| `receipts_documents_rejected_total` | topic | documents rejected by a validator |
| `receipts_documents_deadlettered_total` | topic | poison records routed to deadletter |
| `receipts_verdicts_total` | status | Verifier verdict mix |
| `receipts_overlay_latency_ms` | kind, tier | `compiled_at - event_emitted_at` per overlay |
| `receipts_judge_available` | | 1 when the judge answered, 0 when it could not |

The API also exposes `/healthz` and `/metrics`. Structured JSON logs carry
`match_id` and document ids.

Tracing: agent runs use the Agent Framework spans; our stage spans
(`interpret`, `explain`, `verify`, `render`) share the trace id of the claim
lineage. The deployment sets `APPLICATIONINSIGHTS_RESOURCE_ID`,
`TELEMETRY_EXPORTER=azure_monitor` and `AZURE_CLIENT_ID`; the code must build
the Azure Monitor exporter with `DefaultAzureCredential` (never a connection
string). That exporter lives in `services/common/.../telemetry.py`, which is
owned by the foundation lane - see `.agent/QUESTIONS.md`.

The workbook (`monitoring/workbook.json`) covers requirement 4.1: documents per
topic, rejected and dead-lettered counts, verdict mix, p50/p95 latency per kind
and tier, and judge availability.

## Foundry

`main.bicep` outputs `FOUNDRY_PROJECT_ENDPOINT`. App identities get the Azure AI
Developer and Cognitive Services OpenAI User roles on the account, so the eval
harness can mirror results to the project on a best-effort basis (preview). The
local harness stays the source of truth for published numbers.

## Cost

Smallest SKUs that can pass the smoke test: Container Apps consumption with
scale-to-zero (API kept at one replica), Event Hubs Standard 1 TU, Postgres
Burstable B1ms with 32 GB, ACR Basic, 30-day Log Analytics retention. Order of
magnitude for a demo day:

| Resource | Estimate per day |
|---|---|
| Container Apps (API warm, workers on demand) | ~$3 |
| Event Hubs Standard (1 TU) | ~$0.40 |
| Postgres B1ms + 32 GB | ~$0.75 |
| Log Analytics / App Insights ingestion | ~$0.50 |
| Container registry Basic | ~$0.17 |
| Foundry model usage (demo tokens) | ~$1-5 |
| **Total** | **~$6-10/day** |

The budget defaults to $100/month with an 80% actual-spend alert. Confirm SKUs
against the Azure pricing calculator in the target region before the demo.

## Fallback when Azure is unavailable

The full demo runs locally: `make demo` with the in-process bus and memory
store, and the recorded LLM cassettes (`LLM_MODE=replay`). No Azure resource is
needed for the local path; the smoke test and CD are the only cloud-only steps.
`make azure-fallback` rehearses what is available locally (the foundation suite)
and runs `make demo` as soon as the integration lane provides `scripts/demo.py`.
`make accept-azure` therefore runs every offline check and skips (with an
explicit message) the Bicep compiler and deployed smoke test when the tools or
credentials are absent - it never fakes a pass.

## Offline validation

- `python infra/tools/check_bicep.py infra` - delimiters, module graph,
  composition, tags, literal secrets, role allowlist, hubs, scale policy.
- `python infra/tools/check_grants.py <migrations>` - the runtime role can only
  SELECT/INSERT.
- `python infra/tools/check_manifests.py .` - azd project, Dockerfiles,
  parameters, workbook.
- `python -m pytest -q infra/tests` - mutation tests for the checkers.
- `az bicep build --file main.bicep` and `az bicep lint --file main.bicep` -
  pending an environment with the Azure CLI.

# Lane azure (spec 07): Azure deployment and operations

Worktree: `receipts-wt/azure`, branch `lane/07-azure-deploy`.

## Human-gated: access confirmation (task 1)

Task 1 of `.kiro/specs/07-azure-deploy/tasks.md` needs a human with an Azure
subscription. Nothing in this lane makes cloud calls or asks for credentials.
Pending confirmation, to be recorded here when available:

- Subscription id and region: **not yet confirmed**.
- Quota for the four model deployments (`MODEL_ANALYST`, `MODEL_NARRATOR`,
  `MODEL_JUDGE`, `MODEL_TRANSLATOR`): **not yet confirmed**.
- Permission to create a Foundry project and role assignments: **not yet confirmed**.
- Entra ID tenant and the Postgres Entra administrator UPN: **not yet provided**.

If a model is unavailable in the chosen region, the deployment names and the
model behind them are parameters in `infra/main.parameters.json`; change them
there without touching code.

## Environment note

`az` (and therefore `az bicep build`) is not installed in the development
environment used for this lane. Bicep is validated offline by
`infra/tools/check_bicep.py` (structure, module graph, tagging, secret scan,
scale policy) and `az bicep build` remains pending in an environment with the
Azure CLI. The same applies to `azd`, Docker image builds and the deployed
smoke test: they are wired, skip cleanly, and are listed at the end of this
document.

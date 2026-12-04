# Receipts

Receipts is a local-first, contract-driven system for generating synthetic football match events, analyzing match state, verifying claims, and producing replay overlays. It is organized as independent services that exchange validated documents through frozen JSON contracts.

The project is designed for deterministic, offline development: seeded generation and synthetic fixtures let service lanes be tested before their upstream implementations exist.

## Highlights

- Frozen JSON contracts, validators, and example fixtures
- Shared validation, bus, storage, LLM cassette, and telemetry foundations
- Deterministic synthetic match generation
- Independent service lanes with fixture-first acceptance tests
- Local demo and replay workflow
- Specs and tooling for parallel development with coding agents

## Architecture

Services do not import one another. They communicate through documents that match the contracts in `contracts/`.

```text
generator -> event -> stats -> snapshot -> agents -> claim -> verifier
                                                  ^            |
                                                  |            v
                                                  +-- verdict -> agents
                                                                 |
                                                                 v
web <- API <- overlay <- verified claim <- agents
```

| Path | Purpose |
| --- | --- |
| `contracts/` | Frozen schemas, validators, fixtures, and contract tests |
| `services/common/` | Shared bus, store, LLM, configuration, and telemetry utilities |
| `services/generator/` | Deterministic synthetic match and tracking event generation |
| `services/stats/` | Match snapshots and state calculations |
| `services/verifier/` | Verification of deterministic and causal claims |
| `services/agents/` | Analyst, narration, translation, and recap workflow |
| `services/overlay/` | Replay overlay compilation and resolution |
| `services/evals/` | Evaluation data, metrics, and reporting |
| `services/api/` | API and server-sent event delivery |
| `services/azure/` | Azure deployment infrastructure |
| `services/web/` | Web replay interface |
| `config/` | Demo and runtime configuration |
| `docs/` | Build plan and repository documentation |
| `.kiro/specs/` | Lane requirements, designs, tasks, and acceptance criteria |
| `agents/` | Parallel-agent protocol and worktree tooling |

## Requirements

- Python 3.12+
- GNU Make
- A POSIX-style shell

## Setup

Create a virtual environment and install the project in editable mode:

```bash
make setup
```

## Common commands

```bash
# Run the frozen contract suite
make contracts

# Check the contract lock file
make contracts-lock-check

# Run foundation acceptance checks
make accept-foundation

# Run a lane's acceptance tests
make accept-generator

# Run all configured acceptance targets
make accept

# Run the local demo
make demo

# Run the cloud-backed demo
make demo-live

# Generate repository reports
make report

# Run lint checks
make lint
```

Lane targets follow the `make accept-<lane>` convention. Available lanes are listed in the top-level `Makefile`.

## Contract rules

Contracts are interfaces, and validators are acceptance tests:

1. Treat `contracts/` as read-only. Document contract defects rather than changing frozen contract files.
2. Validate every service output before it is stored or emitted.
3. Fail closed: claims without a verified verdict must not be shown, recapped, or used as evidence.
4. Test services against fixtures in `contracts/examples/` before relying on upstream services.
5. Keep behavior deterministic for the same seed and inputs, apart from wall-clock fields.
6. Use synthetic data only.

See [`AGENTS.md`](AGENTS.md) for the full coding-agent instructions.

## Development lanes

The build is divided into foundation, generator, stats engine, verifier, agent pipeline, overlay compiler, evaluation harness, Azure, web, and demo-integration lanes. Each lane has its own specification and acceptance criteria under [`.kiro/specs/`](.kiro/specs/). The service dependencies and planned build sequence are described in [`docs/BUILD_PLAN.md`](docs/BUILD_PLAN.md).

## Parallel agent workflow

The repository includes tooling for working on lanes in separate git worktrees:

```bash
python scripts/lanes.py scaffold          # Create lane stubs and Make fragments
python scripts/lanes.py create --setup    # Create a worktree for every lane
python scripts/lanes.py prompts           # Generate launch prompts
python scripts/lanes.py list              # Show lane and worktree status
python scripts/lanes.py sync              # Rebase lane branches onto main
python scripts/lanes.py gate <lane>       # Run a lane merge gate
```

See [`agents/README.md`](agents/README.md) and [`agents/PROTOCOL.md`](agents/PROTOCOL.md) for workflow guidance.

## Testing

Run the contract suite and lint checks with:

```bash
make contracts
make lint
```

For lane-specific verification, run its acceptance target:

```bash
make accept-<lane>
```

## License

No license file is currently present. Confirm use and distribution terms with the repository owner.

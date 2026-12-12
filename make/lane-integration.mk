# Owned by lane integration. Edit only from the integration worktree.
#
# The integration lane joins the merged services. The acceptance target runs the
# offline replay chain twice (determinism), runs the fault-injection harness, and
# validates the exported run against every contract and end-to-end invariant.
# `make accept` remains the full gate (every lane first); this target is the
# integration slice that can run in one offline session.

INTEGRATION_OUT ?= out/demo/accept
INTEGRATION_ARGS ?= --local --minutes 5 --speed 0 --no-serve

.PHONY: accept-integration integration-demo integration-fixture integration-twice integration-check integration-faults integration-report integration-invariants

integration-demo:
	$(PY) scripts/demo.py $(INTEGRATION_ARGS) --out $(INTEGRATION_OUT)

# Task 1: chain stats, verifier, agents (rules only) and overlay on the frozen
# example stream and validate everything. Bounded to 10 match minutes.
integration-fixture:
	$(PY) scripts/demo.py --local --minutes 10 --speed 0 --no-serve \
		--cut contracts/examples/valid/match_stream.jsonl --out $(INTEGRATION_OUT)-fixture
	$(PY) scripts/check_run.py --run-dir $(INTEGRATION_OUT)-fixture

# Two replay runs must produce identical documents apart from wall-clock fields.
integration-twice:
	$(PY) scripts/demo.py $(INTEGRATION_ARGS) --out $(INTEGRATION_OUT) --twice

integration-check:
	$(PY) scripts/check_run.py --run-dir $(INTEGRATION_OUT)/a

integration-faults:
	$(PY) scripts/demo.py $(INTEGRATION_ARGS) --out $(INTEGRATION_OUT)/faults --faults

integration-report:
	$(PY) scripts/report.py --run-dir $(INTEGRATION_OUT)/a

# Local invariant tests for the integration scripts (FC-1 duplicate teams, strict JSON).
integration-invariants:
	$(PY) -m pytest -q tests

accept-integration: contracts integration-fixture integration-invariants
	$(PY) scripts/demo.py $(INTEGRATION_ARGS) --out $(INTEGRATION_OUT) --twice --faults
	$(PY) scripts/check_run.py --run-dir $(INTEGRATION_OUT)/a
	$(PY) scripts/check_run.py --run-dir $(INTEGRATION_OUT)/a --compare $(INTEGRATION_OUT)/b
	@echo "ACCEPT-INTEGRATION OK"

# Spec 09 task 11: `make accept` runs every lane first and then the integration
# checks. Adding a prerequisite merges into the root target without replacing
# its recipe (GNU make keeps the last recipe, which is the root one).
accept: accept-integration

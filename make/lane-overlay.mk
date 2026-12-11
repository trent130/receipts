# Owned by lane overlay. Edit only from the overlay worktree.
export PYTHONPATH := $(CURDIR)/services/overlay/src$(if $(PYTHONPATH),:$(PYTHONPATH))

EXAMPLES := contracts/examples/valid
OVERLAY_OUT := out/overlay
COMPILE_OVERLAY = $(PY) -m overlay compile \
	--events $(EXAMPLES)/match_stream.jsonl \
	--claims $(EXAMPLES)/claims.json \
	--verdicts $(EXAMPLES)/verdicts.json \
	--snapshots $(EXAMPLES)/snapshots.json \
	--profiles $(EXAMPLES)/profiles.json \
	--compiled-at 2026-10-14T10:00:00.000Z

.PHONY: accept-overlay overlay-compile overlay-check overlay-runner-check

# The spec's acceptance is: validate.py --overlays with snapshots and profiles on the
# demo match, resolver property tests (tests/test_resolver_property.py) and the
# verified-only gate tests (tests/test_compile.py), all part of the suite below.
# The runner's incremental output is checked explicitly too: the append-only store
# must remain a valid resolved timeline after every batch.
#
# overlay-check depends on overlay-compile: it reads $(OVERLAY_OUT)/overlays.jsonl,
# which overlay-compile creates. GNU make runs prerequisites in parallel under -j, so
# an unordered sibling prerequisite can start before the file exists.
accept-overlay: overlay-check overlay-runner-check
	$(PY) -m pytest -q services/overlay
	$(PY) -m ruff check services/overlay

overlay-runner-check:
	$(PY) -m pytest -q services/overlay/tests/test_runner.py services/overlay/tests/review

# Compile the demo match (contracts/examples/valid) twice and prove the stream
# is deterministic apart from the wall-clock latency block.
overlay-compile:
	rm -rf $(OVERLAY_OUT)
	mkdir -p $(OVERLAY_OUT)
	$(COMPILE_OVERLAY) --out $(OVERLAY_OUT)/overlays.jsonl \
		--streams-dir $(OVERLAY_OUT)/streams --metrics-out $(OVERLAY_OUT)/metrics.json > /dev/null
	$(COMPILE_OVERLAY) --out $(OVERLAY_OUT)/overlays-again.jsonl > /dev/null
	$(PY) -c 'import json, sys; strip = lambda p: [{k: v for k, v in json.loads(line).items() if k != "latency"} for line in open(p)]; sys.exit(0 if strip("$(OVERLAY_OUT)/overlays.jsonl") == strip("$(OVERLAY_OUT)/overlays-again.jsonl") else "overlay output is not deterministic")'

# The validator is the acceptance test: the compiled stream and the example
# stream are checked with snapshots and profiles supplied.
overlay-check: overlay-compile
	$(PY) contracts/validate.py $(EXAMPLES)/match_stream.jsonl \
		--claims $(EXAMPLES)/claims.json --verdicts $(EXAMPLES)/verdicts.json \
		--overlays $(OVERLAY_OUT)/overlays.jsonl \
		--snapshots $(EXAMPLES)/snapshots.json --profiles $(EXAMPLES)/profiles.json
	$(PY) contracts/validate.py $(EXAMPLES)/match_stream.jsonl \
		--claims $(EXAMPLES)/claims.json --verdicts $(EXAMPLES)/verdicts.json \
		--overlays $(EXAMPLES)/overlays.jsonl \
		--snapshots $(EXAMPLES)/snapshots.json --profiles $(EXAMPLES)/profiles.json

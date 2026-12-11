# Owned by lane stats. Edit only from the stats worktree.
export PYTHONPATH := $(CURDIR)/services/stats/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-stats
# Task 9 acceptance: the suite includes the differential test against stats_ref
# (6.1) and the 90-minute p95 benchmark (5.1); the CLI's real output is then
# checked by the frozen validator with both --snapshots and --state (6.2).
accept-stats:
	$(PY) -m pytest -q services/stats
	$(PY) -m stats --events tests/golden/demo-20min.jsonl \
		--snapshots-out out/stats-demo-snapshots.json \
		--state-out out/stats-demo-state.json
	$(PY) contracts/validate.py tests/golden/demo-20min.jsonl \
		--snapshots out/stats-demo-snapshots.json \
		--state out/stats-demo-state.json

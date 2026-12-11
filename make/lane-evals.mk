# Owned by lane evals. Edit only from the evals worktree.
export PYTHONPATH := $(CURDIR)/services/evals/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-evals
accept-evals:
	$(PY) -m pytest -q services/evals
	$(PY) -m evals build-fixture --out out/eval-fixture --no-minimums \
		--set-version 0.1.0
	$(PY) contracts/validate.py --eval out/eval-fixture/manifest.json
	$(PY) -m evals audit --manifest out/eval-fixture/manifest.json
	$(PY) -m evals freeze --manifest out/eval-fixture/manifest.json \
		--record out/eval-fixture/FROZEN.json
	$(PY) -m evals run --manifest out/eval-fixture/manifest.json \
		--verifier evals.testing.ExactVerifier --split test \
		--verifier-version 0.1.0 \
		--report out/eval-report-fixture.md
	$(PY) -m evals run --manifest contracts/examples/eval/manifest.json \
		--verifier evals.testing.ExactVerifier --split test \
		--verifier-version 0.1.0 --rewriter evals.testing.ScriptedRewriter \
		--report out/eval-report-smoke.md

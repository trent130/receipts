# Owned by lane verifier. Edit only from the verifier worktree.
export PYTHONPATH := $(CURDIR)/services/verifier/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-verifier
accept-verifier:
	$(PY) -m pytest -q services/verifier
	$(PY) -c "from verifier.eval import evaluate_manifest; import json; r=evaluate_manifest('contracts/examples/eval/manifest.json', snapshots=json.load(open('contracts/examples/valid/snapshots.json')), llm_factory=None); assert r['gates']['deterministic_catch_rate'] == 1.0, r; assert r['counts']['pending'] == 0, r"

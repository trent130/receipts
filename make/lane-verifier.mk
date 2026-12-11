# Owned by lane verifier. Edit only from the verifier worktree.
export PYTHONPATH := $(CURDIR)/services/verifier/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-verifier
accept-verifier:
	$(PY) -m ruff check services/verifier
	$(PY) -m pytest -q services/verifier
	$(PY) -m verifier check --events contracts/examples/valid/match_stream.jsonl --claims contracts/examples/valid/claims.json --snapshots contracts/examples/valid/snapshots.json --out out/verifier/verdicts.json
	$(PY) contracts/validate.py contracts/examples/valid/match_stream.jsonl --claims contracts/examples/valid/claims.json --verdicts out/verifier/verdicts.json --snapshots contracts/examples/valid/snapshots.json
	$(PY) -m verifier eval --manifest contracts/examples/eval/manifest.json --snapshots contracts/examples/valid/snapshots.json --out out/verifier/eval.json
	$(PY) contracts/validate.py --eval contracts/examples/eval/manifest.json

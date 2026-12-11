# Owned by lane agents. Edit only from the agents worktree.
export PYTHONPATH := $(CURDIR)/services/agents/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-agents
accept-agents:
	$(PY) -m pytest -q services/agents
	$(PY) -m agents.acceptance --workdir out/acceptance

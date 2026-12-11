# Owned by lane web. Edit only from the web worktree.
export PYTHONPATH := $(CURDIR)/services/api/src$(if $(PYTHONPATH),:$(PYTHONPATH))

.PHONY: accept-web web-types web-test web-e2e

# Acceptance: the API contract suite, then the web type-generation check and
# unit/component tests (and the Playwright demo replay when a browser is present).
accept-web:
	$(PY) -m pytest -q services/api
	cd apps/web && PATH="$(dir $(PYTHON)):$$PATH" pnpm test:accept

web-types:
	cd apps/web && pnpm check:types

web-test:
	cd apps/web && pnpm test

web-e2e:
	cd apps/web && PATH="$(dir $(PYTHON)):$$PATH" pnpm e2e

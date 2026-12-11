# Owned by lane azure. Edit only from the azure worktree.

.PHONY: accept-azure azure-ci azure-offline azure-bicep azure-smoke azure-fallback

# Offline checks: no Azure CLI, no credentials, no network.
azure-offline:
	$(PY) infra/tools/check_bicep.py infra
	$(PY) infra/tools/check_grants.py services/common/src/receipts_common/store/migrations
	$(PY) infra/tools/check_manifests.py .
	$(PY) -m pytest -q infra/tests
	$(PY) -m pytest -q services/common

# Real compiler when available; skipped with an explicit message otherwise.
azure-bicep:
	@if command -v az >/dev/null 2>&1; then \
		az bicep build --file infra/main.bicep --stdout > /dev/null && \
		az bicep lint --file infra/main.bicep; \
	elif command -v bicep >/dev/null 2>&1; then \
		bicep build infra/main.bicep --stdout > /dev/null; \
	else \
		echo "SKIP: az/bicep not installed in this environment; offline structural checks ran instead"; \
	fi

# Deployed smoke test: only with explicit opt-in and a real API URL.
azure-smoke:
	@if [ "$(AZURE_SMOKE)" = "1" ]; then \
		$(PY) infra/scripts/smoke.py --base-url "$${API_BASE_URL:?set API_BASE_URL to the deployed API}"; \
	else \
		echo "SKIP: deployed smoke test (set AZURE_SMOKE=1 API_BASE_URL=https://... with Azure access)"; \
	fi

azure-ci: azure-offline azure-bicep
accept-azure: azure-ci azure-smoke

# Requirement 6.3: the demo must run fully locally when Azure is unavailable.
# The integration lane owns scripts/demo.py; until it exists the local
# foundation path is the rehearsal.
azure-fallback:
	$(PY) -m pytest -q services/common
	@if [ -f scripts/demo.py ]; then \
		$(MAKE) demo; \
	else \
		echo "SKIP: scripts/demo.py (integration lane) is not present; local foundation path rehearsed instead"; \
	fi

# FlexSoC developer commands. Hardware stage execution stays in `fx`.
.DEFAULT_GOAL := help

UV ?= uv
RUN := $(UV) run --no-sync
TEST ?=
K ?=
PYTEST_ARGS ?=
PYTEST := $(RUN) python -m pytest -v --capture=fd --tb=short -rfEs --durations=20

# TEST selects a file or test node; K filters test names when needed.
UNIT := $(if $(TEST),$(TEST),tests/unit)
INTEGRATION := $(if $(TEST),$(TEST),tests/integration)
E2E := $(if $(TEST),$(TEST),tests/e2e --ignore=tests/e2e/ip/asic)
E2E_ASIC := $(if $(TEST),$(TEST),tests/e2e/ip/asic)
FILTER := $(if $(K),-k "$(K)",)

.PHONY: help setup doctor lint test test-all unit integration e2e e2e-asic clean clean-py clean-build clean-all

help: ## Show available developer workflows
	@printf '\nFlexSoC development\n\n'
	@awk 'BEGIN {FS = ":.*##"} /^[a-z][a-z0-9-]*:.*##/ {printf "  %-15s %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))
	@printf '\nSelect a specific test:\n'
	@printf '  make unit TEST=tests/unit/spec/test_spec_flow.py\n'
	@printf '  make integration TEST=tests/integration/dv/model/test_config_spec_model_flow.py\n'
	@printf '  make e2e TEST=tests/e2e/ip/l1/test_l1_release_flow.py\n'
	@printf '  make unit K=validation PYTEST_ARGS="-x"\n'
	@printf '  make e2e-asic TEST=tests/e2e/ip/asic/test_asic_workflow.py\n\n'
	@printf 'Reference fixture workflows (step by step; activate .venv first):\n'
	@printf '  python scripts/run_ip_flow.py --profile single\n'
	@printf '  python scripts/run_ip_flow.py --profile multi\n'
	@printf '  python scripts/run_ip_flow.py --profile ethernet\n'
	@printf '  Full by default: L1 Save/Load, then RTL, Lint, CDC, RDC, DV and Coverage.\n'
	@printf '  RTL through CDC/RDC without simulation:\n'
	@printf '  python scripts/run_ip_flow.py --profile multi --flow rtl --cdc --rdc\n'
	@printf '  Single-interface flow with FORMAL:\n'
	@printf '  python scripts/run_ip_flow.py --profile multi --itf axi_lite --formal\n'
	@printf '  After resolving reviews, publish from the restored L1/L2 workspace:\n'
	@printf '  python scripts/run_ip_flow.py --profile gpio --flow publish --run PATH --library LIBRARY\n'
	@printf '  python scripts/run_ip_flow.py --help\n\n'

setup: ## Install the locked development environment
	@test -f uv.lock || { echo 'Missing uv.lock'; exit 2; }
	$(UV) sync --locked

doctor: ## Check installed tools and environment with FlexSoC
	$(RUN) fx doctor

lint: ## Lint active Python interfaces, APIs, tasks and tests
	$(RUN) ruff check src/flexsoc/interfaces/cli src/flexsoc/api src/flexsoc/executors src/flexsoc/tasks tests/support tests/unit tests/integration tests/e2e

# Separate recursive calls enforce phase order even with make -j.
# Full campaigns reject skips; focused targets keep their existing options.
test: ## Run strict Unit, Integration and non-ASIC E2E tests in order
	@test -z "$(TEST)$(K)" || { echo 'Use TEST or K with a focused test target'; exit 2; }
	$(MAKE) unit _STRICT=--require-eda
	$(MAKE) integration _STRICT=--require-eda
	$(MAKE) e2e _STRICT=--require-eda

test-all: test ## Run the strict regression, then the ASIC E2E suite last
	$(MAKE) e2e-asic _STRICT=--require-eda

unit: ## Run all Unit tests, or TEST=path / K=expression
	$(PYTEST) $(UNIT) $(FILTER) $(_STRICT) $(PYTEST_ARGS)

integration: ## Run all Integration tests, or TEST=path / K=expression
	$(PYTEST) $(INTEGRATION) $(FILTER) $(_STRICT) $(PYTEST_ARGS)

e2e: ## Run E2E tests except the ASIC implementation suite
	$(PYTEST) $(E2E) $(FILTER) $(_STRICT) $(PYTEST_ARGS)

e2e-asic: ## Run the full ASIC E2E workflows, including physical implementation
	$(PYTEST) $(E2E_ASIC) $(FILTER) $(_STRICT) $(PYTEST_ARGS)

clean: clean-py clean-build ## Remove Python caches and build artifacts
	@echo '>> Clean complete'

clean-py: ## Remove bytecode and Python tool caches
	@find . -type d -name '__pycache__' -prune -exec rm -rf {} +
	@find . -type f \( -name '*.pyc' -o -name '*.pyo' -o -name '*.pyd' \) -delete
	@rm -rf .pytest_cache .ruff_cache .mypy_cache

clean-build: ## Remove local packaging/build outputs
	@find . -type d -name '*.egg-info' -prune -exec rm -rf {} +
	@rm -rf build dist .coverage htmlcov flow/build

clean-all: clean ## Also remove the local repository workspace (not external workspaces)
	@rm -rf workspace

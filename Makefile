# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
.DEFAULT_GOAL := help
UV ?= uv
PY ?= 3.14
# Same rule engine (markdownlint 0.42.2) as the VS Code markdownlint extension.
MARKDOWNLINT ?= npx --yes markdownlint-cli2@0.24.2
CSPELL ?= npx --yes -p cspell@10.7.0 -p @cspell/dict-de-de@4.1.5 cspell
AIOAPPKETTLE_LOCAL ?= ../ws.558
MANIFEST := custom_components/appkettle/manifest.json
# Library version pinned in manifest.json (aioappkettle==X.Y.Z).
AIOAPPKETTLE_PIN := $(shell grep -o '"aioappkettle==[^"]*"' $(MANIFEST) | tr -d '"' | cut -d= -f3)
CI_GROUPS ?= --all-groups

.PHONY: help setup markdownlint spell ci-deps lint format typecheck reuse test build traceability traceability-check audit docs docs-serve check dev-bundle clean \
	version-show version-check version-pin version-bump \
	version-integration-major version-integration-minor version-integration-patch

help: ## Show available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-27s %s\n", $$1, $$2}'

setup: ## Create the virtual environment with locked development dependencies from PyPI
	$(UV) sync --python $(PY)

ci-deps: ## CI: install locked dependencies and the manifest pin from PyPI; run tools with UV_NO_SYNC=1
	@test -n "$(AIOAPPKETTLE_PIN)" || { echo "no aioappkettle==X.Y.Z pin in $(MANIFEST)" >&2; exit 1; }
	$(UV) venv --python $(PY)
	set -e; req=$$(mktemp); \
	trap 'rm -f "$$req"' EXIT; \
	$(UV) export --quiet --locked --no-emit-project $(CI_GROUPS) -o "$$req"; \
	grep -Fxq "aioappkettle==$(AIOAPPKETTLE_PIN) \\" "$$req" || \
		{ echo "uv.lock does not match the aioappkettle manifest pin" >&2; exit 1; }; \
	$(UV) pip install --require-hashes -r "$$req"

lint: ## Run ruff lint and format checks
	$(UV) run ruff check .
	$(UV) run ruff format --check .

markdownlint: ## Lint all Markdown files (needs Node.js)
	$(MARKDOWNLINT)

spell: ## Check spelling in every tracked text file (needs Node.js)
	$(CSPELL) --no-progress --dot --gitignore "**"

format: ## Apply ruff fixes and formatting
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: ## Run strict mypy
	$(UV) run mypy

reuse: ## Check SPDX license headers (REUSE)
	$(UV) run reuse lint

test: ## Run tests with coverage
	$(UV) run pytest --cov --cov-report=term --cov-report=xml

traceability: ## Regenerate the traceability matrix and the requirements manifest
	$(UV) run belaypin trace

traceability-check: ## Fail if the traceability matrix is stale or inconsistent
	$(UV) run belaypin trace --check

audit: ## Check the GitHub repository settings (read-only, needs gh)
	$(UV) run belaypin audit

version-show: ## Show the integration version and the pinned and installed library versions
	$(UV) run belaypin version show

version-check: ## Fail on an invalid version, a library pin other than the installed library or a stale changelog
	$(UV) run belaypin version check

version-pin: ## Pin the installed aioappkettle version in manifest.json
	$(UV) run belaypin version pin

version-bump: ## Bump the integration version: PART=major|minor|patch
	@test -n "$(PART)" || { echo "usage: make version-bump PART=major|minor|patch"; exit 2; }
	$(UV) run belaypin version bump $(PART)

version-integration-major: ## Bump the integration MAJOR version (breaking change)
	@$(MAKE) --no-print-directory version-bump PART=major

version-integration-minor: ## Bump the integration MINOR version (new feature)
	@$(MAKE) --no-print-directory version-bump PART=minor

version-integration-patch: ## Bump the integration PATCH version (bug fix)
	@$(MAKE) --no-print-directory version-bump PART=patch

docs: ## Build the documentation site (warnings are errors)
	$(UV) run sphinx-build -W --keep-going -b html docs docs/_build/html

docs-serve: ## Serve the documentation with live reload on http://127.0.0.1:8000
	$(UV) run sphinx-autobuild docs docs/_build/html

check: lint markdownlint spell typecheck reuse test traceability-check version-check build docs ## Run every local quality gate

build: ## Package the integration as dist/appkettle.zip for HACS releases
	mkdir -p dist
	rm -f dist/appkettle.zip
	cd custom_components/appkettle && zip -qr ../../dist/appkettle.zip . -x '__pycache__/*'

dev-bundle: ## Build dist/appkettle-dev.zip (integration with embedded library) for manual HA tests
	$(UV) run --python $(PY) --with-editable "$(AIOAPPKETTLE_LOCAL)" python scripts/build_dev_bundle.py --output dist/dev-bundle
	rm -f dist/appkettle-dev.zip
	cd dist/dev-bundle && zip -qr ../appkettle-dev.zip custom_components

clean: ## Remove build and cache artifacts
	rm -rf dist build .mypy_cache .ruff_cache .pytest_cache .coverage htmlcov docs/_build

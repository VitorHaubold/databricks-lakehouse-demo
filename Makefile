SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

MAX_LINES := 300
SOURCE_GLOBS := '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'

.DEFAULT_GOAL := help
.PHONY: help setup data lint imports unused test test-spark check tf-check

help: ## List the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

# Used by later targets: `$(MAKE) require-FOO` fails when FOO is empty. The Makefile never includes .env.
require-%:
	@if [ -z "$${$*:-}" ]; then echo "$* is empty. Load .env first: set -a; source .env; set +a" >&2; exit 1; fi

setup: ## Python env, pre-commit hook, frontend packages
	uv sync
	if command -v pre-commit >/dev/null; then pre-commit install; else uvx pre-commit install; fi
	if [ -f frontend/package.json ]; then cd frontend && npm install; fi

M5_COMPETITION := m5-forecasting-accuracy
M5_RAW := data/m5/raw

data: ## Download the M5 files from Kaggle and write the subset to data/m5
	$(MAKE) require-KAGGLE_API_TOKEN
	if [ ! -f $(M5_RAW)/sales_train_evaluation.csv ]; then \
		uvx --with six kaggle==2.2.5 competitions download $(M5_COMPETITION) -p $(M5_RAW) \
		&& uv run python -m zipfile -e $(M5_RAW)/$(M5_COMPETITION).zip $(M5_RAW); \
	fi
	uv run python scripts/prepare_m5.py

lint: ## ruff (lint and format check) and the file-length check
	uv run ruff check .
	uv run ruff format --check .
	git ls-files --cached --others --exclude-standard -z -- $(SOURCE_GLOBS) \
		| xargs -0 -r wc -l \
		| awk '$$2 != "total" && $$1 > $(MAX_LINES) {print $$2 ": " $$1 " lines (max $(MAX_LINES))"; bad=1} END {exit bad}'

imports: ## import-linter: module boundaries
	uv run lint-imports

unused: ## vulture (dead code) and deptry (unused or missing packages)
	uv run vulture
	uv run deptry src

test: ## pytest unit tests (without the spark marker)
	uv run pytest -m "not spark"

test-spark: ## Local PySpark + Delta tests (exit 5, no tests collected, is OK until M4)
	uv run pytest -m spark || [ $$? -eq 5 ]

check: lint imports unused test ## Everything that runs in seconds; runs before every commit

tf-check: ## terraform fmt -check and validate for every stack
	@echo "no Terraform stacks yet"

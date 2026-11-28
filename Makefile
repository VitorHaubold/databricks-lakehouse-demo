SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

MAX_LINES := 300
SOURCE_GLOBS := '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'

.DEFAULT_GOAL := help
.PHONY: help setup data lint imports unused test test-spark check tf-check tf-plan-bootstrap tf-bootstrap tf-plan-aws tf-aws

help: ## List the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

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

TF_STACKS := infra/aws/bootstrap infra/aws/main
BOOTSTRAP := infra/aws/bootstrap
AWS_MAIN := infra/aws/main

tf-check: ## terraform fmt -check and validate for every stack
	for d in $(TF_STACKS); do \
		terraform -chdir=$$d fmt -check -recursive \
		&& terraform -chdir=$$d init -backend=false -input=false >/dev/null \
		&& terraform -chdir=$$d validate -no-color \
		|| exit 1; \
	done

# Plan a stack, then run the plan guard on it: $(call tf-plan,<stack dir>)
define tf-plan
terraform -chdir=$(1) plan -input=false -out=plan.out
terraform -chdir=$(1) show -json plan.out > $(1)/plan.json
uv run python scripts/plan_guard.py $(1)/plan.json
endef

tf-plan-bootstrap: ## Plan the state bucket and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository
	terraform -chdir=$(BOOTSTRAP) init -input=false
	$(call tf-plan,$(BOOTSTRAP))

tf-bootstrap: tf-plan-bootstrap ## Apply the guarded bootstrap plan (Vitor only)
	terraform -chdir=$(BOOTSTRAP) apply -input=false plan.out
	@echo "Copy into .env: TF_STATE_BUCKET=$$(terraform -chdir=$(BOOTSTRAP) output -raw bucket_name)"

tf-plan-aws: export TF_VAR_state_bucket = $(TF_STATE_BUCKET)
tf-plan-aws: ## Plan the OIDC role and budget and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository require-TF_STATE_BUCKET require-TF_VAR_alert_email
	terraform -chdir=$(AWS_MAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(AWS_MAIN))

tf-aws: tf-plan-aws ## Apply the guarded aws/main plan (Vitor only)
	terraform -chdir=$(AWS_MAIN) apply -input=false plan.out
	@echo "Role ARN: $$(terraform -chdir=$(AWS_MAIN) output -raw role_arn) (add as GitHub secret AWS_ROLE_ARN in M8)"

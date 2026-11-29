SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

MAX_LINES := 300
SOURCE_GLOBS := '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'

.DEFAULT_GOAL := help
.PHONY: help setup data lint imports unused test test-spark check tf-check tf-plan-bootstrap tf-bootstrap tf-plan-aws tf-aws tf-plan-platform tf-platform tf-plan-project tf-project sp-secrets source-secrets catalogs upload replay deploy run teardown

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
	uv run deptry lakehouse sources datamarts

test: ## pytest unit tests (without the spark marker)
	uv run pytest -m "not spark"

test-spark: ## Local PySpark + Delta tests on synthetic data (needs Java 17)
	uv run pytest -m spark

check: lint imports unused test ## Everything that runs in seconds; runs before every commit

TF_STACKS := infra/aws/bootstrap infra/aws/main infra/databricks/platform infra/databricks/project infra/databricks/account
BOOTSTRAP := infra/aws/bootstrap
AWS_MAIN := infra/aws/main
PLATFORM := infra/databricks/platform
PROJECT := infra/databricks/project

tf-check: ## terraform fmt -check and validate for every stack
# A separate data dir keeps validation away from a stack's real (S3) backend, which needs credentials.
	for d in $(TF_STACKS); do \
		terraform -chdir=$$d fmt -check -recursive \
		&& TF_DATA_DIR=.terraform/validate terraform -chdir=$$d init -backend=false -input=false >/dev/null \
		&& TF_DATA_DIR=.terraform/validate terraform -chdir=$$d validate -no-color \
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
	@echo "Role ARN: $$(terraform -chdir=$(AWS_MAIN) output -raw role_arn) (the GitHub secret AWS_ROLE_ARN)"

catalogs: ## Create the three catalogs with SQL, before tf-platform (Free Edition workaround; Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID
	uv run python scripts/create_catalogs.py

tf-plan-platform: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-plan-platform: ## Plan catalogs, groups, service principals and the warehouse import, then the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID
	terraform -chdir=$(PLATFORM) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(PLATFORM))

tf-platform: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-platform: tf-plan-platform ## Apply the guarded platform plan (Vitor only)
	terraform -chdir=$(PLATFORM) apply -input=false plan.out
	terraform -chdir=$(PLATFORM) output service_principal_application_ids

# Fails unless ENV is dev, staging or prod.
require-env-value:
	@case "$(ENV)" in dev|staging|prod) ;; *) echo "ENV must be dev, staging or prod (got '$(ENV)'). Example: make tf-plan-project ENV=dev" >&2; exit 1;; esac

tf-plan-project: export TF_VAR_env = $(ENV)
tf-plan-project: ## Plan schemas, volumes and grants for ENV=dev|staging|prod, then the plan guard (no apply)
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE
	terraform -chdir=$(PROJECT) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION \
		-backend-config=key=databricks/project/$(ENV).tfstate
	$(call tf-plan,$(PROJECT))

tf-project: export TF_VAR_env = $(ENV)
tf-project: tf-plan-project ## Apply the guarded project plan for ENV=... (Vitor only)
	terraform -chdir=$(PROJECT) apply -input=false plan.out

TARGETS ?= env,github

source-secrets: ## Write source API keys (FRED_API_KEY, ...) from .env into the supply_chain_<env> scopes (Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE
	uv run python scripts/put_secrets.py $(if $(ENVS),--envs $(ENVS))

sp-secrets: ## Create SP OAuth secrets into .env and GitHub (Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE $(if $(findstring github,$(TARGETS)),require-TF_VAR_github_repository)
	uv run python scripts/sp_secrets.py --targets $(TARGETS)

M5_LANDING = dbfs:/Volumes/$(ENV)_supply_chain/landing/m5

upload: ## Upload the M5 backfill, calendar and prices to ENV's landing volume
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE
	for part in sales_wide calendar sell_prices; do \
		databricks fs cp -r --overwrite data/m5/landing/$$part $(M5_LANDING)/$$part || exit 1; \
	done

replay: ## Release one weekly sales file (WEEK=1..4) to ENV's landing volume
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE
	@case "$(WEEK)" in 1|2|3|4) ;; *) echo "WEEK must be 1, 2, 3 or 4 (got '$(WEEK)')" >&2; exit 1;; esac
	databricks fs cp -r --overwrite "data/m5/feed/week=$(WEEK)" "$(M5_LANDING)/sales_feed/week=$(WEEK)"

deploy: ## Deploy the bundle to ENV=dev (staging and prod are deployed by CI)
	$(MAKE) require-env-value ENV=$(ENV)
	@if [ "$(ENV)" != "dev" ]; then echo "staging and prod are deployed by CI (ENV=$(ENV))" >&2; exit 1; fi
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_alert_email
	databricks bundle deploy -t $(ENV) --var notification_email=$$TF_VAR_alert_email

run: ## Run the pipeline job in ENV=dev
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_alert_email
	databricks bundle run -t $(ENV) --var notification_email=$$TF_VAR_alert_email stockout_radar_pipeline

# People only. Order: dev bundle, project stacks (prod, staging, dev), aws/main. The platform stack and the state bucket stay.
teardown: export TF_VAR_state_bucket = $(TF_STATE_BUCKET)
teardown: ## Destroy the dev bundle, the three project stacks and aws/main (Vitor only; needs CONFIRM=yes)
	@if [ "$(CONFIRM)" != "yes" ]; then \
		echo "make teardown would destroy, in this order:" >&2; \
		echo "  1. the dev bundle (job and files): databricks bundle destroy -t dev" >&2; \
		echo "  2. the project stack (schemas, volumes, grants, and with them their data) of prod, staging, then dev" >&2; \
		echo "  3. infra/aws/main (the GitHub OIDC role, the budget and the SNS topic)" >&2; \
		echo "It leaves the staging and prod bundles (printed for you), the platform stack and the state bucket." >&2; \
		echo "Run it again with CONFIRM=yes to go ahead: make teardown CONFIRM=yes" >&2; \
		exit 1; \
	fi
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_alert_email require-TF_VAR_github_repository
	@echo "Staging and prod bundles were deployed by CI as their service principals, so this target does not destroy them."
	@echo "Run these yourself (they need the application IDs: terraform -chdir=$(PLATFORM) output service_principal_application_ids):"
	@echo '  databricks bundle destroy -t staging --var run_as_application_id=<application ID of sp_stockout_radar_staging> --var notification_email="$$TF_VAR_alert_email"'
	@echo '  databricks bundle destroy -t prod --var run_as_application_id=<application ID of sp_stockout_radar_prod> --var app_application_id=<application ID of sp_stockout_radar_app> --var notification_email="$$TF_VAR_alert_email"'
	@echo "If a project destroy stops because a schema still holds tables, run DROP SCHEMA ... CASCADE in the SQL editor and run make teardown CONFIRM=yes again."
	databricks bundle destroy -t dev --auto-approve --var notification_email="$$TF_VAR_alert_email"
	for env in prod staging dev; do \
		terraform -chdir=$(PROJECT) init -input=false -reconfigure \
			-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION \
			-backend-config=key=databricks/project/$$env.tfstate \
		&& TF_VAR_env=$$env terraform -chdir=$(PROJECT) destroy -input=false -auto-approve \
		|| exit 1; \
	done
	terraform -chdir=$(AWS_MAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	terraform -chdir=$(AWS_MAIN) destroy -input=false -auto-approve
	@echo "Done. Left on purpose, remove by hand if nothing else uses them:"
	@echo "  - $(PLATFORM): the catalogs and the starter warehouse have prevent_destroy (other projects can share them)."
	@echo "  - The state bucket stockout-radar-tfstate-<account id>: empty all object versions, then terraform -chdir=$(BOOTSTRAP) destroy."

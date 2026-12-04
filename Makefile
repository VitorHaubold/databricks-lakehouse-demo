SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

MAX_LINES := 300
SOURCE_GLOBS := '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'

.DEFAULT_GOAL := help
.PHONY: help setup lint imports unused test test-spark check tf-check tf-plan-bootstrap tf-bootstrap tf-plan-aws tf-aws tf-plan-platform tf-platform tf-plan-project tf-project sp-secrets catalogs replay teardown

help: ## List the targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

# Used by later targets: `$(MAKE) require-FOO` fails when FOO is empty. The Makefile never includes .env.
require-%:
	@if [ -z "$${$*:-}" ]; then echo "$* is empty. Load .env first: set -a; source .env; set +a" >&2; exit 1; fi

setup: ## Python env, pre-commit hook, frontend packages
	uv sync
	if command -v pre-commit >/dev/null; then pre-commit install; else uvx pre-commit install; fi
	if [ -f frontend/package.json ]; then cd frontend && npm install; fi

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
	uv run deptry lakehouse

test: ## pytest unit tests (without the spark marker)
	uv run pytest -m "not spark"

test-spark: ## Local PySpark + Delta tests on hand-made data (needs Java 17)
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

# The settings every stack and the guard take: TF_VAR_domain and TF_VAR_project (.env). They are
# required wherever a plan runs, because the guard checks every name against them.
# GUARD_ARGS passes extra options to the guard, e.g. GUARD_ARGS="--allow-replace 'databricks_app.context[0]'".
# Plan a stack, then run the plan guard on it: $(call tf-plan,<stack dir>[,<extra plan args>[,<guard args>]])
define tf-plan
terraform -chdir=$(1) plan -input=false $(2) -out=plan.out
terraform -chdir=$(1) show -json plan.out > $(1)/plan.json
uv run python scripts/plan_guard.py $(1)/plan.json --domain "$$TF_VAR_domain" --project "$$TF_VAR_project" $(3) $(GUARD_ARGS)
endef

tf-plan-bootstrap: ## Plan the state bucket and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository require-TF_VAR_domain require-TF_VAR_project
	terraform -chdir=$(BOOTSTRAP) init -input=false
	$(call tf-plan,$(BOOTSTRAP))

tf-bootstrap: tf-plan-bootstrap ## Apply the guarded bootstrap plan (Vitor only)
	terraform -chdir=$(BOOTSTRAP) apply -input=false plan.out
	@echo "Copy into .env: TF_STATE_BUCKET=$$(terraform -chdir=$(BOOTSTRAP) output -raw bucket_name)"

tf-plan-aws: export TF_VAR_state_bucket = $(TF_STATE_BUCKET)
tf-plan-aws: ## Plan the OIDC role and budget and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository require-TF_STATE_BUCKET require-TF_VAR_alert_email require-TF_VAR_domain require-TF_VAR_project
	terraform -chdir=$(AWS_MAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(AWS_MAIN))

tf-aws: tf-plan-aws ## Apply the guarded aws/main plan (Vitor only)
	terraform -chdir=$(AWS_MAIN) apply -input=false plan.out
	@echo "Role ARN: $$(terraform -chdir=$(AWS_MAIN) output -raw role_arn) (the GitHub secret AWS_ROLE_ARN)"

catalogs: ## Create the three catalogs with SQL, before tf-platform (Free Edition workaround; Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID require-TF_VAR_domain
	uv run python scripts/create_catalogs.py

tf-plan-platform: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-plan-platform: ## Plan catalogs, groups, service principals and the warehouse import, then the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID require-TF_VAR_domain require-TF_VAR_project
	terraform -chdir=$(PLATFORM) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(PLATFORM))

tf-platform: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-platform: tf-plan-platform ## Apply the guarded platform plan (Vitor only)
	terraform -chdir=$(PLATFORM) apply -input=false plan.out
	terraform -chdir=$(PLATFORM) output service_principal_application_ids

# The jobs repo, checked out next to this one. The project stack reads its platform.yml and jobs/*/settings.yml.
JOBS_ROOT ?= ../databricks-lakehouse-demo-jobs

require-jobs-root:
	@if [ ! -d "$(JOBS_ROOT)/jobs" ]; then echo "$(JOBS_ROOT)/jobs does not exist. Clone https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs next to this repo, or set JOBS_ROOT=<path to the jobs repo>." >&2; exit 1; fi

# Fails unless ENV is dev, staging or prod.
require-env-value:
	@case "$(ENV)" in dev|staging|prod) ;; *) echo "ENV must be dev, staging or prod (got '$(ENV)'). Example: make tf-plan-project ENV=dev" >&2; exit 1;; esac

tf-plan-project: export TF_VAR_env = $(ENV)
tf-plan-project: ## Plan schemas, volumes and grants for ENV=dev|staging|prod from the jobs repo (JOBS_ROOT), then the plan guard (no apply)
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-jobs-root JOBS_ROOT=$(JOBS_ROOT)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_domain require-TF_VAR_project
	terraform -chdir=$(PROJECT) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION \
		-backend-config=key=databricks/project/$(ENV).tfstate
	$(call tf-plan,$(PROJECT),-var jobs_root=$(abspath $(JOBS_ROOT)),--repo-root $(abspath $(JOBS_ROOT)))

tf-project: export TF_VAR_env = $(ENV)
tf-project: tf-plan-project ## Apply the guarded project plan for ENV=... (Vitor only)
	terraform -chdir=$(PROJECT) apply -input=false plan.out

TARGETS ?= env,github

# SECRETS_REPO=<owner>/<jobs repo> puts the staging and prod secrets into the jobs repo, which deploys them.
sp-secrets: ## Create SP OAuth secrets into .env and GitHub; SECRETS_REPO= picks the repo (Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_project $(if $(and $(findstring github,$(TARGETS)),$(if $(SECRETS_REPO),,x)),require-TF_VAR_github_repository)
	uv run python scripts/sp_secrets.py --targets $(TARGETS) $(if $(SECRETS_REPO),--repo $(SECRETS_REPO))

M5_LANDING = dbfs:/Volumes/$(ENV)_$(TF_VAR_domain)/landing/m5

replay: ## Release one staged weekly sales file (WEEK=1..4) into the sales_feed folder of ENV's landing volume
	$(MAKE) require-env-value ENV=$(ENV)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_domain
	@case "$(WEEK)" in 1|2|3|4) ;; *) echo "WEEK must be 1, 2, 3 or 4 (got '$(WEEK)')" >&2; exit 1;; esac
	databricks fs cp -r --overwrite "$(M5_LANDING)/_feed/week=$(WEEK)" "$(M5_LANDING)/sales_feed/week=$(WEEK)"

# People only. Order: project stacks (prod, staging, dev), aws/main. The bundles are destroyed from the jobs repo first. The platform stack and the state bucket stay.
teardown: export TF_VAR_state_bucket = $(TF_STATE_BUCKET)
teardown: ## Destroy the three project stacks and aws/main; prints the bundle commands (Vitor only; needs CONFIRM=yes)
	@if [ "$(CONFIRM)" != "yes" ]; then \
		echo "make teardown would destroy, in this order:" >&2; \
		echo "  1. nothing for the bundles: they live in the jobs repo (the commands are printed for you)" >&2; \
		echo "  2. the project stack (schemas, volumes, grants, and with them their data) of prod, staging, then dev" >&2; \
		echo "  3. infra/aws/main (the GitHub OIDC role, the budget and the SNS topic)" >&2; \
		echo "It leaves the dev, staging and prod bundles (their commands are printed), the platform stack and the state bucket." >&2; \
		echo "Run it again with CONFIRM=yes to go ahead: make teardown CONFIRM=yes" >&2; \
		exit 1; \
	fi
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_alert_email require-TF_VAR_github_repository require-TF_VAR_domain require-TF_VAR_project
	@echo "The bundles live in the jobs repo, so this target destroys none of them. Staging and prod were deployed by its CI as service principals."
	@echo "Run these yourself, from the jobs repo, BEFORE the project stacks go (the staging and prod ones need the application IDs: terraform -chdir=$(PLATFORM) output service_principal_application_ids):"
	@echo '  databricks bundle destroy -t dev --var notification_email="$$TF_VAR_alert_email" --var platform_version=<pinned in platform.yml>'
	@echo '  databricks bundle destroy -t staging --var run_as_application_id=<application ID of sp_<project>_staging> --var notification_email="$$TF_VAR_alert_email" --var platform_version=<pinned in platform.yml>'
	@echo '  databricks bundle destroy -t prod --var run_as_application_id=<application ID of sp_<project>_prod> --var app_application_id=<application ID of sp_<project>_app> --var notification_email="$$TF_VAR_alert_email" --var platform_version=<pinned in platform.yml>'
	@echo "If a project destroy stops because a schema still holds tables, run DROP SCHEMA ... CASCADE in the SQL editor and run make teardown CONFIRM=yes again."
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
	@echo "  - The state bucket $(subst _,-,$(TF_VAR_project))-tfstate-<account id>: empty all object versions, then terraform -chdir=$(BOOTSTRAP) destroy."

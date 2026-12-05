SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

MAX_LINES := 300
SOURCE_GLOBS := '*.py' '*.ts' '*.tsx' '*.sql' '*.tf'

.DEFAULT_GOAL := help
.PHONY: help setup lint imports unused test test-spark check tf-check tf-plan-bootstrap tf-bootstrap tf-plan-aws tf-aws tf-plan-domain tf-domain tf-plan-shared tf-shared sp-secrets catalogs replay teardown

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

TF_STACKS := infra/aws/bootstrap infra/aws/main infra/databricks/shared infra/databricks/domain infra/databricks/account
BOOTSTRAP := infra/aws/bootstrap
AWS_MAIN := infra/aws/main
SHARED := infra/databricks/shared
DOMAIN := infra/databricks/domain

tf-check: ## terraform fmt -check and validate for every stack
# A separate data dir keeps validation away from a stack's real (S3) backend, which needs credentials.
	for d in $(TF_STACKS); do \
		terraform -chdir=$$d fmt -check -recursive \
		&& TF_DATA_DIR=.terraform/validate terraform -chdir=$$d init -backend=false -input=false >/dev/null \
		&& TF_DATA_DIR=.terraform/validate terraform -chdir=$$d validate -no-color \
		|| exit 1; \
	done

# The AWS stacks name everything after TF_VAR_platform_name (.env); the Databricks stacks take the
# domain and project from each jobs repo's platform.yml. The guard checks every name against them.
# GUARD_ARGS passes extra options to the guard, e.g. GUARD_ARGS="--allow-replace 'aws_sns_topic.budget_alerts'".
# Plan a stack, then run the plan guard on it: $(call tf-plan,<stack dir>,<extra plan args>,<guard args>)
define tf-plan
terraform -chdir=$(1) plan -input=false $(2) -out=plan.out
terraform -chdir=$(1) show -json plan.out > $(1)/plan.json
uv run python scripts/plan_guard.py $(1)/plan.json $(3) $(GUARD_ARGS)
endef

tf-plan-bootstrap: ## Plan the state bucket and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository require-TF_VAR_platform_name
	terraform -chdir=$(BOOTSTRAP) init -input=false
	$(call tf-plan,$(BOOTSTRAP),,--stack bootstrap)

tf-bootstrap: tf-plan-bootstrap ## Apply the guarded bootstrap plan (Vitor only)
	terraform -chdir=$(BOOTSTRAP) apply -input=false plan.out
	@echo "Copy into .env: TF_STATE_BUCKET=$$(terraform -chdir=$(BOOTSTRAP) output -raw bucket_name)"

tf-plan-aws: ## Plan the budget and its SNS topic and run the plan guard (no apply)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_VAR_github_repository require-TF_STATE_BUCKET require-TF_VAR_alert_email require-TF_VAR_platform_name
	terraform -chdir=$(AWS_MAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(AWS_MAIN),,--stack aws)

tf-aws: tf-plan-aws ## Apply the guarded aws/main plan (Vitor only)
	terraform -chdir=$(AWS_MAIN) apply -input=false plan.out

catalogs: ## Create the twelve layer catalogs with SQL, before tf-shared (Free Edition workaround; Vitor only)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID
	uv run python scripts/create_catalogs.py

# A domain's jobs repo, checked out next to this one (tf-plan-domain, sp-secrets, replay).
JOBS_ROOT ?= ../databricks-lakehouse-demo-jobs
# Every domain's jobs repo, comma-separated (no spaces in the paths), for the shared stack.
JOBS_ROOTS ?= $(JOBS_ROOT)
comma := ,
space := $(empty) $(empty)
JOBS_ROOT_LIST = $(foreach root,$(subst $(comma), ,$(JOBS_ROOTS)),$(abspath $(root)))
# A key of a jobs root's platform.yml, read (and checked) by lakehouse.generate: $(READ_SETTING) <root> domain|project
READ_SETTING := uv run --quiet python -c 'import sys; from pathlib import Path; from lakehouse.generate import read_settings; print(getattr(read_settings(Path(sys.argv[1])), sys.argv[2]))'

require-jobs-root:
	@if [ ! -f "$(JOBS_ROOT)/platform.yml" ]; then echo "$(JOBS_ROOT)/platform.yml does not exist. Clone https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs next to this repo, or set JOBS_ROOT=<path to the jobs repo>." >&2; exit 1; fi

# Fails unless ENV is dev, staging or prod.
require-env-value:
	@case "$(ENV)" in dev|staging|prod) ;; *) echo "ENV must be dev, staging or prod (got '$(ENV)'). Example: make replay SOURCE=m5 ENV=dev WEEK=1" >&2; exit 1;; esac

tf-plan-domain: ## Plan a domain's service principals, catalog grants and secret scopes from JOBS_ROOT's platform.yml, then the plan guard (no apply)
	$(MAKE) require-jobs-root JOBS_ROOT=$(JOBS_ROOT)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE
	domain=$$($(READ_SETTING) "$(JOBS_ROOT)" domain) \
	&& terraform -chdir=$(DOMAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION \
		-backend-config=key=databricks/domains/$$domain.tfstate
	$(call tf-plan,$(DOMAIN),-var jobs_root=$(abspath $(JOBS_ROOT)),--stack domain --jobs-root $(abspath $(JOBS_ROOT)))

tf-domain: tf-plan-domain ## Apply the guarded domain plan for JOBS_ROOT (Vitor only)
	terraform -chdir=$(DOMAIN) apply -input=false plan.out
	terraform -chdir=$(DOMAIN) output service_principal_application_ids

tf-plan-shared: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-plan-shared: export TF_VAR_jobs_roots = [$(subst $(space),$(comma),$(foreach root,$(JOBS_ROOT_LIST),"$(root)"))]
tf-plan-shared: ## Plan the layer catalogs and the warehouse with its access list for every domain in JOBS_ROOTS, then the plan guard (no apply; after the domain applies)
	for root in $(JOBS_ROOT_LIST); do $(MAKE) --no-print-directory require-jobs-root JOBS_ROOT=$$root; done
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-DATABRICKS_WAREHOUSE_ID
	terraform -chdir=$(SHARED) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	$(call tf-plan,$(SHARED),,--stack shared $(foreach root,$(JOBS_ROOT_LIST),--jobs-root $(root)))

tf-shared: export TF_VAR_warehouse_id = $(DATABRICKS_WAREHOUSE_ID)
tf-shared: export TF_VAR_jobs_roots = [$(subst $(space),$(comma),$(foreach root,$(JOBS_ROOT_LIST),"$(root)"))]
tf-shared: tf-plan-shared ## Apply the guarded shared plan (Vitor only)
	terraform -chdir=$(SHARED) apply -input=false plan.out

TARGETS ?= env,github

# The staging and prod secrets go into the platform repo's environments <domain>-staging and <domain>-prod
# (TF_VAR_github_repository, or REPO=<owner>/<platform repo>). Domain and project come from JOBS_ROOT's platform.yml.
sp-secrets: ## Create SP OAuth secrets into .env and the platform repo's GitHub environments for JOBS_ROOT's domain (Vitor only)
	$(MAKE) require-jobs-root JOBS_ROOT=$(JOBS_ROOT)
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE $(if $(and $(findstring github,$(TARGETS)),$(if $(REPO),,x)),require-TF_VAR_github_repository)
	uv run python scripts/sp_secrets.py --jobs-root "$(JOBS_ROOT)" --targets $(TARGETS) $(if $(REPO),--repo $(REPO))

replay: ## Release one staged weekly file (SOURCE=<source job> WEEK=1..4 ENV=) in ENV_bronze's landing volume; the _feed/sales_feed layout is the sample domain's; moves to the jobs repo after v3
	$(MAKE) require-env-value ENV=$(ENV)
	@test -n "$(SOURCE)" || { echo "SOURCE is empty. Example: make replay SOURCE=m5 ENV=dev WEEK=1" >&2; exit 1; }
	$(MAKE) require-DATABRICKS_CONFIG_PROFILE
	@case "$(WEEK)" in 1|2|3|4) ;; *) echo "WEEK must be 1, 2, 3 or 4 (got '$(WEEK)')" >&2; exit 1;; esac
	landing="dbfs:/Volumes/$(ENV)_bronze/$(SOURCE)/landing" \
	&& databricks fs cp -r --overwrite "$$landing/_feed/week=$(WEEK)" "$$landing/sales_feed/week=$(WEEK)"

# People only. Order: the domain stack of JOBS_ROOT, then aws/main. The bundles are destroyed from the jobs repo first. The shared stack and the state bucket stay.
teardown: ## Destroy JOBS_ROOT's domain stack and aws/main (Vitor only; needs CONFIRM=yes)
	@if [ "$(CONFIRM)" != "yes" ]; then \
		echo "make teardown would destroy, in this order:" >&2; \
		echo "  1. nothing for the bundles: they live in the jobs repo (destroy them there first)" >&2; \
		echo "  2. the domain stack of $(JOBS_ROOT) (its service principals, catalog grants and secret scopes)" >&2; \
		echo "  3. infra/aws/main (the budget and the SNS topic)" >&2; \
		echo "It leaves the bundles, the shared stack and the state bucket." >&2; \
		echo "Run it again with CONFIRM=yes to go ahead: make teardown CONFIRM=yes" >&2; \
		exit 1; \
	fi
	$(MAKE) require-jobs-root JOBS_ROOT=$(JOBS_ROOT)
	$(MAKE) require-AWS_PROFILE require-AWS_REGION require-TF_STATE_BUCKET require-DATABRICKS_CONFIG_PROFILE require-TF_VAR_alert_email require-TF_VAR_github_repository require-TF_VAR_platform_name
	@echo "The bundles live in the jobs repo, so this target destroys none of them: run databricks bundle destroy there for dev, staging and prod first."
	domain=$$($(READ_SETTING) "$(JOBS_ROOT)" domain) \
	&& terraform -chdir=$(DOMAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION \
		-backend-config=key=databricks/domains/$$domain.tfstate \
	&& terraform -chdir=$(DOMAIN) destroy -input=false -auto-approve -var jobs_root=$(abspath $(JOBS_ROOT))
	terraform -chdir=$(AWS_MAIN) init -input=false -reconfigure \
		-backend-config=bucket=$$TF_STATE_BUCKET -backend-config=region=$$AWS_REGION
	terraform -chdir=$(AWS_MAIN) destroy -input=false -auto-approve
	@echo "Done. Left on purpose, remove by hand if nothing else uses them:"
	@echo "  - $(SHARED): the catalogs and the starter warehouse have prevent_destroy (every domain shares them)."
	@echo "  - The state bucket $(subst _,-,$(TF_VAR_platform_name))-tfstate-<account id>: empty all object versions, then terraform -chdir=$(BOOTSTRAP) destroy."

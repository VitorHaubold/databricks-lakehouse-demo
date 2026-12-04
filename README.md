# Databricks Lakehouse Demo: Stockout Radar

[![CI](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml?query=branch%3Amain)

**Which stores risk running out of which items next week, and why?** Stockout Radar answers that with a governed Databricks lakehouse:
- **Unity Catalog:** one catalog per environment (dev, staging, prod), schema-level grants, groups and service principals.
- **Modeling:** a medallion lakehouse feeding a Kimball bus (conformed dimensions shared by datamarts).
- **Everything as code:** Terraform for Databricks and AWS, Databricks Asset Bundles for the jobs, GitHub Actions for CI/CD.
- **Data:** real Walmart M5 sales (from Kaggle) and real Open-Meteo weather, ingested by job tasks. Inventory is simulated and labeled as such.
- **Consumer:** a local Next.js app reads the gold views through a read-only service principal.

This is a live project, in two repositories:
- **This repo is the platform:** the `lakehouse` wheel (shared checks, run bookkeeping, `dq_checks`), the agent context server (`stockout-context`), the Terraform stacks, the Next.js app, and the reusable CI/CD workflows. A `platform-v*` tag publishes a release.
- **The jobs repo, [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs),** holds the jobs (`jobs/<name>/`), the Databricks bundle and the job notebook tests. It pins a platform release and calls this repo's reusable workflows: every merge to its `main` deploys and runs staging, and a `v*` tag on a commit that passed staging deploys prod.

> **The jobs live in their own repo (2026-12-02).** The jobs, the bundle and the job notebook tests moved to [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs), and this repo deleted them (DECISIONS #89). To roll back, check out the `pre-split` tag of this repo, or revert the commit that moved the jobs out.

## Architecture

What runs today, in each of the three environments:

```mermaid
flowchart LR
  subgraph SRC[Sources]
    K[M5 on Kaggle<br/>job m5, step ingest]
    OM[Open-Meteo API<br/>job open_meteo, step ingest]
  end
  KEY[(secret scope<br/>supply_chain_env)] -. Kaggle token .-> K
  subgraph CAT["Unity Catalog · dev_ / staging_ / prod_supply_chain"]
    L[landing<br/>one volume per source]
    B[bronze<br/>append-only, each file loaded once]
    S[silver<br/>dedupe + MERGE + rules]
    SIM[silver sim_* tables<br/>simulated inventory, labeled]
    C[conformed<br/>dim_date, dim_store, dim_item]
    M[stockout_risk mart<br/>facts + vw_* views]
    O[ops<br/>runs, quality, quarantine,<br/>reconciliation, drift + contract checks]
  end
  APP[Next.js app<br/>app service principal, read-only]
  K --> L
  OM --> L
  L --> B --> S --> C --> M
  S --> SIM --> M
  S -. rule failures .-> O
  M -- vw_* views --> APP
  O -- quality page --> APP
  TF[Terraform<br/>catalogs, schemas, volumes, grants,<br/>service principals, secret scopes] -.-> CAT
  subgraph CICD[GitHub Actions]
    PR[jobs repo PR: checks] --> STG[merge: deploy + full run in staging,<br/>green only on SUCCESS] --> PRD[v* tag on that commit:<br/>deploy prod]
  end
```

The jobs repo deploys one orchestrator job that runs one job per source and per mart, in order: `m5`, `open_meteo`, `conformed_dimensions`, `stockout_risk`. The jobs check their own work (reconciliation against the source, and the mart's `gold_checks` step for stale gold and the risk row count). It ends with `dq_checks`, which runs even when an earlier job failed:
- quality rules of the run;
- a schema drift check: every table in the environment matches the `CREATE` in code;
- a consumer contract check: the columns the app reads still exist with their types.

## Governance at a glance

| Area | How it works here |
|---|---|
| Environments | Three catalogs, `dev_supply_chain`, `staging_supply_chain` and `prod_supply_chain`, each with the same schemas (`landing`, `bronze`, `silver`, `conformed`, `gold`, `stockout_risk`, `ops`) |
| Identities | `sp_stockout_radar_staging` and `sp_stockout_radar_prod` run the jobs. `sp_stockout_radar_app` only reads prod. The groups `supply_chain_engineers` and `supply_chain_analysts` |
| Access | Engineers: all privileges on dev, read on staging and prod. Each environment's service principal: what the pipeline needs, per schema. Analysts: read on prod's conformed dimensions and marts. The app: read on `stockout_risk` and `ops` only ([infra/databricks/platform](infra/databricks/platform), [infra/databricks/project](infra/databricks/project)) |
| Secrets | One scope per environment (`supply_chain_dev`, `supply_chain_staging`, `supply_chain_prod`). Engineers write dev. Each service principal reads its own environment's scope. Only admins write staging and prod. Source API keys never touch a laptop `.env` |
| Promotion | A PR runs the checks. A merge deploys staging and runs the whole pipeline there, green only on `SUCCESS`. A `v*` tag on a commit that passed staging deploys prod. Nobody edits staging or prod by hand |
| Guardrails | A Terraform plan guard ([scripts/plan_guard.py](scripts/plan_guard.py)) refuses deletes, replacements and off-pattern names. CODEOWNERS is enforced by a test. Also: schema drift and consumer contract checks, reconciliation, quarantine, gitleaks in pre-commit and CI |
| AI agents | Rules for humans and agents live in [AGENTS.md](AGENTS.md) and [.claude/settings.json](.claude/settings.json). The repo's permission rules deny agents Terraform applies and state changes, secret creation, force pushes and pushes to `main`, and deploying staging or prod |

The full model, and how each rule is enforced, is in [docs/GOVERNANCE.md](docs/GOVERNANCE.md).

## Where to look

| Topic | Paths |
|---|---|
| Legacy wide CSV → Delta medallion, with reconciliation | [jobs/m5/](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs/tree/main/jobs/m5) in the jobs repo (the notebooks `02_bronze`, `03_silver_reference`, `04_silver_sales` and `05_reconcile`). The schema restructure: new schemas built side by side, row counts compared, then the old ones dropped (DECISIONS #60, #65 in [docs/DECISIONS.md](docs/DECISIONS.md)) |
| Job design and its cost | The measured job-split trade-off, DECISIONS #62 in [docs/DECISIONS.md](docs/DECISIONS.md); the Free Edition limits in [docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md) |
| CI/CD across dev, staging and prod | [.github/workflows/](.github/workflows/) (`ci.yml`, `platform-release.yml` and the reusable `jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml`; the jobs repo's `deploy.yml` and `release.yml` call them), [docs/GOVERNANCE.md](docs/GOVERNANCE.md), [scripts/plan_guard.py](scripts/plan_guard.py) |
| Terraform across environments | [infra/aws/bootstrap](infra/aws/bootstrap), [infra/aws/main](infra/aws/main), [infra/databricks/platform](infra/databricks/platform), and [infra/databricks/project](infra/databricks/project), whose schemas, volumes and grants are derived from the jobs repo's `jobs/` folders (`JOBS_ROOT`) |
| Unity Catalog and access control | [infra/databricks/platform](infra/databricks/platform) (catalogs, groups, service principals, secret scopes), [infra/databricks/project](infra/databricks/project) (schema grants) |
| Data quality and monitoring | [lakehouse/quality](lakehouse/quality), [lakehouse/runtime](lakehouse/runtime), the `ops` schema, and the `dq_checks` task in [lakehouse/tasks](lakehouse/tasks) |
| Adding or changing a job in the workspace UI | [docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md) (the job itself goes into the [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs)) |
| Data modeling | `jobs/conformed_dimensions/` (shared dimensions) and `jobs/stockout_risk/` (star schema, `vw_*` views, the consumer contract in `contract.json`), both in the [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs/tree/main/jobs) |
| How v1 got here, and what's next | The simple-jobs design, where engineers write only PySpark and SQL ([spec](docs/superpowers/specs/2026-11-30-simple-jobs-design.md), [plan](docs/superpowers/plans/2026-11-30-simple-jobs.md)), and the [Roadmap](#roadmap) |

## Measured

Measured in this repo; details in the [first-run section](#6-first-run-in-dev) and in [docs/DECISIONS.md](docs/DECISIONS.md):
- **Reconciliation:** bronze to silver matched 1,053,000 = 1,053,000 backfill rows and 7,619,424 = 7,619,424 units, in dev and in staging (0 quarantined in staging).
- **A fresh build** of every schema from the landing files, measured when the pipeline was split into one job per source and mart (before the v1 conversions): `SUCCESS` in 610 s in dev and 596 s in staging, against about 350 to 375 s as a single job (the trade-off is in DECISIONS #62).
- **Risk output:** 1,500 series per as-of date in `fact_stockout_risk` (10 stores × 150 items).

## Constraints and trade-offs

- **Databricks Free Edition:** serverless only, one small SQL warehouse, at most 5 concurrent job tasks, a daily compute quota, no account console. The design and the job split follow these limits ([docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md)).
- **AWS costs cents a month:** an S3 bucket for Terraform state, an IAM role for GitHub OIDC, a budget with SNS email. Nothing is billed by the hour.
- **Simulated inventory:** M5 has no inventory data, so on-hand stock and purchase orders are simulated, deterministic, and labeled `data_source = 'SIMULATED'` in `sim_*` tables.
- **M5 data:** used under the Kaggle competition rules (non-commercial). It is downloaded by the pipeline and never stored in this repository.

## Roadmap

### v1.0: simpler jobs (done)

Before v1, a new source meant a Python package, its own job file and an admin applying Terraform. The design ([spec](docs/superpowers/specs/2026-11-30-simple-jobs-design.md), [plan](docs/superpowers/plans/2026-11-30-simple-jobs.md)) cut that down to what a data engineer actually writes:

```mermaid
flowchart LR
  subgraph ENG["jobs repo, jobs/name/ · what the engineer writes"]
    N1[01_ingest.ipynb] --> N2[02_bronze.ipynb] --> N3[03_silver.sql] --> N4[04_gold.ipynb]
    ST[settings.yml<br/>description + schedule or run_after]
  end
  ENG --> GEN[jobs/_generate notebook<br/>Run all: writes the job file]
  GEN --> CI[merge: CI applies Terraform,<br/>deploys and runs staging]
  CI --> TAG[v* tag: prod]
  TAG --> RUN[runs on its schedule,<br/>or when its upstream tables update]
```

- **What the engineer writes:** only notebooks and SQL, plus a 2 to 4 line `settings.yml`.
- **Tables:** each job creates its own (`CREATE TABLE IF NOT EXISTS`), and adds new columns through Delta schema evolution on that one write.
- **Scheduling:** each job has its own schedule, or runs when the tables it reads are updated.
- **Infrastructure:** CI applies the Terraform after merge. No person can act as the staging or prod service principal.
- **Ownership:** three rules keep it safe. Each table has one owning job, each source is ingested by one job, and jobs that share a table don't collide.

**v1.0.0 is the simplification, complete:**
1. **The platform pieces:** the generator, table discovery in `jobs/`, the shared `gold` schema, CI applying Terraform, and service principal secrets isolated.
2. **Every existing job is converted** into `jobs/`, one pull request each, each proven equal in staging by row counts and the drift check: Open-Meteo, M5, the conformed dimensions and the stockout-risk mart.
3. **The old structure is deleted:** `sources/`, `datamarts/` and the custom bronze and silver engines are gone. What remains of `lakehouse/` is `check`, the ops tables, `log_run` and `dq_checks` with the drift and contract checks.

After v1, in order:
1. **Fuel prices:** a data engineer builds it from [docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md) as the first new-style job, from dev to prod.
2. **Governance:** a second datamart on the same conformed dimensions, and one additive schema change taken through all three environments.
3. **ETL performance and quality work.**
4. **An agent layer on top of gold:** an MCP server over the `vw_*` views.

## Real vs simulated

| Data | Source | Status |
|---|---|---|
| Daily unit sales, prices, calendar, store and item IDs | Walmart M5 (Kaggle) | **Real** |
| Daily temperature and precipitation | Open-Meteo archive API | **Real** |
| Inventory on hand, purchase orders, lead times, supplier delays | `silver.sim_*` tables | **Simulated** (deterministic, seeded, labeled `data_source = 'SIMULATED'`) |
| Test data | The jobs repo's `tests/generate_synthetic.py`, and `tests/fixtures/jobs/` here | **Synthetic** (tests only) |

M5 has no inventory data, so inventory is simulated. The pipeline replays history: its "today" is 2016-04-24, the last day of the M5 subset. This is a personal portfolio project, not production software.

## Repository layout

| Folder | What it holds |
|---|---|
| `lakehouse/` | The shared platform the notebooks import: `config`, `quality` (the `check` helper and the ops tables), `runtime` (`log_run`), `tasks` (table discovery, the `dq_checks` task and the App restart task), and `validate` and `context` (the job rules and the graph, with the agent server `stockout-context`, its App mode and the `--bridge` client) |
| `.github/workflows/` | `ci.yml`, `platform-release.yml` (publishes the wheel on a `platform-v*` tag) and the reusable `jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml` that the jobs repo calls |
| `infra/`, `frontend/`, `scripts/`, `tests/`, `docs/` | Terraform, the app, laptop scripts, cross-module tests (with two tiny fixture job folders), documentation |

There are no jobs, `databricks.yml` or `resources/` here: they live in the [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) (`jobs/<name>/`, the bundle, the generated job files, the job notebook tests). Python is built as one wheel with the `lakehouse` package; the jobs repo syncs its job folders to the workspace and the wheel tasks read them through `--jobs-dir` (`docs/DECISIONS.md`, #61, #78, #80, #82, #86).

The repository was renamed from `stockout-radar`. Catalogs, jobs, service principals, AWS resources and the Python distribution keep the original project name (`stockout_radar`, `sp_stockout_radar_*`, `stockout-radar-*`), because renaming them would recreate them (`docs/DECISIONS.md`, #73).

## Requirements

| Tool | Version | Used for |
|---|---|---|
| git | any recent | Source control |
| make | any recent | Runs every project command (macOS: included with the Xcode command line tools) |
| Python | 3.12 | Pipeline code (same version as Databricks serverless) |
| uv | 0.13 or later | Python environments and packages; also runs pre-commit (`uvx`) |
| Node.js + npm | 24 or later | The app |
| `libatomic1` | any | Linux only: Node needs it on minimal Ubuntu |
| Terraform | 1.17.x (the stacks require 1.10 or later; CI uses 1.17.2) | Databricks and AWS infrastructure (needs S3 native state locking) |
| Databricks CLI | 1.28 or later (CI uses 1.28.0) | Login, bundle deploy and run (in the jobs repo), `make replay` |
| AWS CLI | v2 | Terraform state, OIDC role, budget |
| `jq` | any | Reading Terraform outputs in the GitHub setup commands |
| gitleaks | 8.x | Secret scanning; the pre-commit hook that `make setup` installs calls it |
| GitHub CLI (`gh`) | 2.x | Repo, environments and secrets (section 8) |
| Java | 17 | Local PySpark tests only (`make test-spark`) |

`make setup` installs the pre-commit hooks (through `uvx` when pre-commit is not installed) and the frontend packages. It does not install gitleaks; install it before your first commit.

Accounts: a [Databricks Free Edition](https://www.databricks.com/learn/free-edition) workspace, an AWS account (expected cost about US$0 a month), a Kaggle account, a GitHub account.

## Setup

Run the sections in order. Each one needs values from the one before.

### 1. Install the tools

macOS (Homebrew):

```bash
brew install git uv node terraform awscli openjdk@17 gitleaks gh jq
brew tap databricks/tap && brew install databricks
uv python install 3.12
```

Linux (bash; `sudo` is needed only for the apt-get line):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash && nvm install --lts
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh
sudo apt-get install -y make jq libatomic1 openjdk-17-jdk   # libatomic1: Node needs it on minimal Ubuntu
uv python install 3.12
# Terraform: https://developer.hashicorp.com/terraform/install
# AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
# gitleaks:   https://github.com/gitleaks/gitleaks/releases
# GitHub CLI: https://github.com/cli/cli#installation
```

Open a new shell afterwards so the new commands are on your `PATH`.

### 2. Clone and configure

```bash
git clone https://github.com/<owner>/databricks-lakehouse-demo.git && cd databricks-lakehouse-demo
cp .env.example .env      # then fill it in as the next sections say
make setup                # Python env, pre-commit hooks, frontend packages
make check                # lint, import rules, dead-code check, unit tests (a few seconds)
git clone https://github.com/<owner>/databricks-lakehouse-demo-jobs.git ../databricks-lakehouse-demo-jobs   # the jobs, next to this repo
```

Fill in `TF_VAR_github_repository` (`<owner>/<repo>` of your copy), `TF_VAR_alert_email` and `AWS_REGION` now. The role that CI assumes trusts exactly that repository. Every other variable is filled in by a later step; the [table below](#environment-variables) says where each value comes from.

`make` never reads `.env`. Load it into every new shell before running a project command, and again after you edit it:

```bash
set -a; source .env; set +a
```

Targets that need a value fail with `<NAME> is empty. Load .env first`.

### 3. Get a Kaggle token

The pipeline downloads the M5 data itself: its first step, `jobs/m5/01_ingest` of the jobs repo, calls Kaggle with your token and writes the files into the landing volume. Nothing is downloaded to your laptop.

1. Create a Kaggle API token (kaggle.com, **Settings**, **API**, **Create new token**). Keep it for section 5, step 9, where it goes into Databricks. It never goes into `.env`.
2. Accept the [M5 competition rules](https://www.kaggle.com/competitions/m5-forecasting-accuracy/rules) with the same Kaggle account (**Join Competition**, **I Understand and Accept**). Until you do, the download fails with HTTP 403.

### 4. AWS

1. Create an AWS account and enable MFA on the root user. Don't create root access keys.
2. Create an admin identity for the CLI and log in:
   - Enable IAM Identity Center.
   - Add a user.
   - Create a permission set from the `AdministratorAccess` policy.
   - Assign the user and the permission set to your AWS account.
   ```bash
   aws configure sso --profile stockout-radar --use-device-code
   aws sts get-caller-identity --profile stockout-radar
   ```
   `configure sso` asks for the access-portal URL (shown in the Identity Center settings), the Identity Center region, the account and the permission set. `--use-device-code` prints a URL and a code instead of opening a browser, which also works over SSH and in WSL. When the session expires, log in again with `aws sso login --profile stockout-radar --use-device-code`.
3. Set `AWS_PROFILE` (the profile name above) in `.env`. Check whether the account already has a GitHub OIDC provider; if it does, set `TF_VAR_create_github_oidc_provider=false` in `.env`:
   ```bash
   aws iam list-open-id-connect-providers --profile stockout-radar
   ```
4. Create the Terraform state bucket (it plans, runs the plan guard, then applies). Copy the printed bucket name into `.env` as `TF_STATE_BUCKET` and load `.env` again:
   ```bash
   set -a; source .env; set +a
   make tf-bootstrap
   ```
   Keep `infra/aws/bootstrap/terraform.tfstate`: it is the local (gitignored) state of the bucket itself.
5. Create the GitHub Actions role and the US$1 budget alert. AWS emails you a subscription confirmation for the budget alerts: confirm it.
   ```bash
   make tf-aws
   ```
   It prints the role ARN, which section 8 needs (it is also `terraform -chdir=infra/aws/main output -raw role_arn`).
6. In the Billing console, open **Cost allocation tags** and activate the `Project` tag. It shows up after step 5 and can take up to 24 hours. The budget counts only resources tagged `Project=stockout-radar`, so it stays silent until the tag is active.

### 5. Databricks

1. Sign up for [Free Edition](https://www.databricks.com/learn/free-edition). Choose **Free Edition**, not the free trial.
2. Copy the workspace URL from the browser address bar into `.env` as `DATABRICKS_HOST` (`https://<your-workspace>.cloud.databricks.com`).
3. Log in with the CLI (OAuth, no token needed). The profile name must match `DATABRICKS_CONFIG_PROFILE` in `.env`:
   ```bash
   set -a; source .env; set +a
   databricks auth login --host "$DATABRICKS_HOST" --profile stockout-radar
   databricks current-user me -p stockout-radar
   ```
   If it fails with `state mismatch`, close old login tabs and run it again with `BROWSER=echo`, then open the printed URL in a private window.
4. Copy the SQL warehouse ID into `.env` as `DATABRICKS_WAREHOUSE_ID` (Free Edition has one warehouse):
   ```bash
   databricks warehouses list -p stockout-radar
   ```
5. Create the two account groups in the workspace UI: **Settings**, **Identity and access**, **Groups**, **Add group**. Name them `supply_chain_engineers` and `supply_chain_analysts`, and add yourself to `supply_chain_engineers`. Unity Catalog accepts only account groups, and on Free Edition Terraform can create only workspace-local ones, so the UI is the only way (`docs/LIMITATIONS_LOG.md`).
6. Create the three catalogs, then the platform. Both need the state bucket from section 4.
   ```bash
   set -a; source .env; set +a
   make catalogs         # creates dev_, staging_ and prod_supply_chain with SQL
   make tf-platform      # imports them, then creates service principals, grants and warehouse permissions
   ```
   `make catalogs` comes first because Free Edition's catalogs API cannot create catalogs on Default Storage, while SQL can; Terraform then adopts the existing catalogs with `import` blocks and manages them from then on. `make tf-platform` plans and runs the plan guard before it applies, and prints the service principal application IDs. Run `make tf-plan-platform` afterwards: the second plan must say `No changes.` That means the workspace matches the code and nothing drifted.
7. Create the service principal OAuth secrets. Without a GitHub repository yet, write only the app's secret to `.env`:
   ```bash
   make sp-secrets TARGETS=env
   set -a; source .env; set +a
   ```
   Secrets last 90 days and are never printed. Every run creates a new secret (the old ones expire on their own), so run it again to rotate.
8. Create this project's schemas, volumes and grants in each environment, then plan once more. The landing volumes come from the jobs repo's `jobs/*/settings.yml`, so it must be checked out next to this repo (section 2); `JOBS_ROOT=<path>` points elsewhere. Once CI is set up, the jobs repo's deploy applies staging and prod itself on every merge and release; applying them by hand here is the one-time bootstrap:
   ```bash
   make tf-project ENV=dev
   make tf-project ENV=staging
   make tf-project ENV=prod
   make tf-plan-project ENV=prod     # No changes.
   ```
9. Put the Kaggle token into the three secret scopes `supply_chain_dev`, `supply_chain_staging` and `supply_chain_prod` (Terraform created the scopes and their access, never a value). Run this once in a scratch notebook in your user folder, in the workspace (**New**, **Notebook**), not in a Git folder; you are a workspace admin, so you can write all three. `dbutils.secrets` can only read, so the SDK writes:
   ```python
   from databricks.sdk import WorkspaceClient

   w = WorkspaceClient()
   for env in ("dev", "staging", "prod"):
       w.secrets.put_secret(scope=f"supply_chain_{env}", key="kaggle_api_token", string_value="<paste the token here>")
   dbutils.secrets.list("supply_chain_dev")  # shows the key name, never the value
   ```
   Delete the notebook afterwards: its revision history keeps whatever you typed. To rotate the token, run the same cell with the new value (`docs/RUNBOOK.md`).
10. Optional check that the app's service principal works (it prints the principal's name, then the prod schemas):
   ```bash
   set -a; source .env; set +a
   env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
     databricks current-user me -o json | jq -r .displayName
   env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
     databricks api post /api/2.0/sql/statements \
     --json "{\"warehouse_id\":\"$DATABRICKS_WAREHOUSE_ID\",\"statement\":\"SHOW SCHEMAS IN prod_supply_chain\",\"wait_timeout\":\"30s\"}" \
     | jq '.status.state, .result.data_array'
   ```

### 6. First run in dev

The jobs and their bundle are in the jobs repo. Run these from it (cloned next to this repo in section 2), with the platform release it pins in `platform.yml`:

```bash
set -a; source .env; set +a
cd ../databricks-lakehouse-demo-jobs
PLATFORM_VERSION=$(sed -n 's/^version: //p' platform.yml)
databricks bundle deploy -t dev --var notification_email="$TF_VAR_alert_email" --var platform_version="$PLATFORM_VERSION"
databricks bundle run -t dev --var notification_email="$TF_VAR_alert_email" --var platform_version="$PLATFORM_VERSION" stockout_radar_pipeline
cd ../databricks-lakehouse-demo
make replay WEEK=1 ENV=dev   # release the next weekly sales file (weeks 1 to 4)
# then run the pipeline job again, from the jobs repo, to ingest it
```

The first run downloads the M5 competition zip from Kaggle in the step `jobs/m5/01_ingest` and writes the subset into the dev landing volume: the backfill, calendar and prices where bronze reads them, and the four weekly files staged in `landing/m5/_feed/`. A second run finds every file in place and downloads nothing. `make replay WEEK=1` copies the staged week into `landing/m5/sales_feed/` inside the volume (no data on your laptop), and the next run loads it.

The bundle deploys to `dev` from a laptop only; staging and prod are deployed by the jobs repo's CI (section 8). `make replay` works for any environment, once that environment's first run has staged the weeks.

`databricks bundle run` can keep waiting after the job has ended. Watch the run in the workspace (**Jobs & Pipelines**, the job `[dev <your user>] stockout_radar_pipeline`), or check it from another shell with `databricks jobs get-run <run-id> -p stockout-radar` (the run ID is in the URL that `bundle run` prints). Stop the waiting command once the run shows a final state.

The job `stockout_radar_pipeline` is an orchestrator. It runs four jobs in order, each in its `jobs/` folder of the jobs repo: `m5`, `open_meteo`, `conformed_dimensions` and `stockout_risk`. It ends with the `dq_checks` task, which runs even if an earlier job failed. The orchestrator passes its run id and `as_of_date` to every child job, so the whole run records under one run id. A child job can also be run alone (`databricks bundle run -t dev m5`, from the jobs repo).

What the runs measured in this repo (dev from a laptop with `databricks bundle run`; staging from the deploy workflow in CI):

| Measurement | Dev | Staging |
|---|---|---|
| Job run, a fresh build of the new schemas from the landing files (serverless, Free Edition) | `SUCCESS` in 610 s; the single job before the split took about 350 to 375 s | `SUCCESS` in 596 s; every data table has the same row count as the legacy staging schemas |
| Task runs and rule results under the orchestrator's run id (staging: the v1.0.0 commit) | 9 task runs, 15 rule results (before the v1 conversions) | 11 task runs, 12 rule results, 0 rows failed |
| Bronze to silver reconciliation (backfill sales rows) | 1,053,000 = 1,053,000 rows and 7,619,424 = 7,619,424 units | 1,053,000 = 1,053,000 rows and 7,619,424 = 7,619,424 units, 0 quarantined |
| Series per as-of date in `fact_stockout_risk` (10 stores x 150 items) | 1,500 | 1,500 |
| `make check` | a few seconds, 123 tests | n/a |

In dev, compared with the old `stockout_radar_<layer>` schemas (since dropped), the new ones hold the same row count in every bronze, silver, dimension and daily fact table, and the risk view has the same 1,500 rows with the same `risk_level` and `top_reason` (floating-point noise of at most 1.1e-13 units in `forecast_units_7d`). Tables that keep history (ops tables, per-as-of-day snapshots, bronze weather files) have fewer rows because the new schemas hold one run.

A green run means `dq_checks` passed: no quality rule failed, every table has the columns the code declares and the views the app reads still have the columns it relies on.

### 7. Run the app

```bash
cd frontend
npm install        # make setup already did this
npm run dev        # http://localhost:3000
npm run check      # ESLint, tsc --noEmit, Vitest
```

`npm run check` also tests the app's queries against the consumer contract, `jobs/stockout_risk/contract.json` in the jobs repo. It reads the jobs repo cloned next to this one (section 2), or the path in `JOBS_ROOT`.

The app reads the root `.env` (not a file in `frontend/`): `DATABRICKS_HOST`, `DATABRICKS_WAREHOUSE_ID`, `DATABRICKS_APP_CLIENT_ID`, `DATABRICKS_APP_CLIENT_SECRET` and `STOCKOUT_RADAR_ENV`. It signs in as the `sp_stockout_radar_app` service principal, which has grants only in `prod`, so keep `STOCKOUT_RADAR_ENV=prod`; with `dev` the first query fails.

Before prod has data (until section 8 has deployed and run it):

| View | What it shows |
|---|---|
| `/` Status | The connection works: workspace reachable, the service principal's identity, warehouse state, and that the prod job is not deployed yet |
| `/quality` | "No data yet" |
| `/risk` | "No data yet" |

Once prod is deployed, **Run pipeline** on the status page starts the prod job, and the quality and risk views fill in when it finishes.

### Agents: the context server

Coding agents (Claude Code, Cursor, VS Code) can ask the repo's rules and the table graph through an MCP server, instead of reading every file. It gives them:

- the rules a job must follow, with ids and fixes (`get_rules`), and `validate` on the files they wrote;
- `scaffold_job`, the files of a new job that already pass `validate`;
- `lineage`, `job_info`, `describe_table`, `job_status` and `explain_failure`: who owns, writes and reads a table, its columns and row count, and the latest runs and failed rules.

The config files `.mcp.json` (Claude Code), `.cursor/mcp.json` and `.vscode/mcp.json` are in both repos. In the jobs repo, where the jobs are written, each starts the server from the pinned platform wheel; here, each starts `uv run --extra context stockout-context` from source, for work on the server itself. To connect (in the jobs repo for job work): run `databricks auth login` for your profile, set `DATABRICKS_CONFIG_PROFILE` (and `DATABRICKS_WAREHOUSE_ID` if the workspace has more than one SQL warehouse), open the repo in the agent and approve the server. The agent should call `start_here` first.

**Through the App (staging).** The same server runs as the Databricks App `mcp-stockout-context`, restarted every night at 04:00 UTC (a Free Edition App stops after 24 hours), so one version serves everyone and admins can see which tools agents call. It queries staging as its own service principal, not as you, and logs each call (who, which tool, which rules failed; never the files) to `staging_supply_chain.ops.context_calls`. Connect with the bridge, which sends your Databricks CLI login to the App:

```bash
APP_URL=$(databricks apps get mcp-stockout-context -o json | jq -r .url)
uv run --extra context stockout-context --bridge "$APP_URL" --profile "$DATABRICKS_CONFIG_PROFILE"
```

In an agent's config file that is the same command (`--bridge <the App url>`, no other options); the jobs repo's config files use the pinned wheel instead of `uv run`. The URL must be an https `*.databricksapps.com` address, because your token goes there. The App's tools do not see your working copy: `validate` takes the files you send, but `lineage` and `job_info` show `main` only. Without the App, the local server above stays the fallback.

It reads `staging` as you, with your own grants (the graph comes from `staging_supply_chain.ops.context_*`, written by every staging deploy), and merges the `jobs/` folder of your working copy (the jobs repo) over it, so a job you have not merged yet shows up. Without a login it still starts: the rules, `validate`, `scaffold_job` and the working copy's graph work, and the tools that read the warehouse say to log in. It refuses to start when it is older than the minimum version staging stores.

### 8. GitHub and CI/CD

Do this after sections 1 to 7. Commands run from this repository's root with `gh` logged in (`gh auth login`) and `.env` loaded. Terraform outputs need your AWS session (`aws sso login`).

Two repositories take part. **This repo publishes `platform-v*` releases** (the wheel and the reusable workflows) and runs its own CI. **The jobs repo holds the `staging` and `prod` environments, their secrets and the deploy workflows**; they are thin callers of this repo's reusable workflows, pinned to a release.

1. Create both repositories (private first) and the two deployment environments in the jobs repo. The platform repo's name must equal `TF_VAR_github_repository`:
   ```bash
   gh repo create <owner>/databricks-lakehouse-demo --private --source . --remote origin
   gh repo create <owner>/databricks-lakehouse-demo-jobs --private --source ../databricks-lakehouse-demo-jobs --remote origin
   gh api -X PUT repos/<owner>/databricks-lakehouse-demo-jobs/environments/staging
   gh api -X PUT repos/<owner>/databricks-lakehouse-demo-jobs/environments/prod
   ```
   The AWS role must trust the jobs repo, because its workflows apply the project stack. New GitHub repositories sign OIDC tokens with an immutable subject built from IDs (`repo:<owner>@<owner_id>/<repo>@<repo_id>:...`). For each repository, if this prints `"use_immutable_subject":true`, copy its `sub_claim_prefix`: the platform repo's into `.env` as `TF_VAR_github_oidc_subject_prefix`, the jobs repo's into `TF_VAR_github_extra_oidc_subject_prefixes`. Load `.env` again and re-apply the AWS stack:
   ```bash
   gh api repos/<owner>/databricks-lakehouse-demo-jobs/actions/oidc/customization/sub
   set -a; source .env; set +a
   make tf-aws
   ```
   Without it, CI fails at the AWS step with `Not authorized to perform sts:AssumeRoleWithWebIdentity`.
2. Set the secrets and the variable that the jobs repo's workflows read (names below match `jobs-deploy.yml` and `jobs-release.yml`; values go through stdin):
   ```bash
   set -a; source .env; set +a
   JOBS=<owner>/databricks-lakehouse-demo-jobs
   printf %s "$DATABRICKS_HOST" | gh secret set DATABRICKS_HOST --repo "$JOBS"
   printf %s "$TF_STATE_BUCKET" | gh secret set TF_STATE_BUCKET --repo "$JOBS"
   printf %s "$AWS_REGION" | gh secret set AWS_REGION --repo "$JOBS"
   printf %s "$(terraform -chdir=infra/aws/main output -raw role_arn)" | gh secret set AWS_ROLE_ARN --repo "$JOBS"
   printf %s "$TF_VAR_alert_email" | gh secret set ALERT_EMAIL --repo "$JOBS"
   gh variable set APP_APPLICATION_ID --repo "$JOBS" --body "$(terraform -chdir=infra/databricks/platform output -json service_principal_application_ids | jq -r .app)"
   ```
3. Create the staging and prod service principal secrets as environment secrets of the jobs repo (`DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET` in each environment). Valid 90 days; run it again to rotate:
   ```bash
   make sp-secrets TARGETS=github SECRETS_REPO=<owner>/databricks-lakehouse-demo-jobs
   ```
4. Push this repo. This starts `ci.yml`. Then publish the platform release the jobs repo pins (the version in `pyproject.toml`; `platform-release.yml` builds the wheel and attaches it to a GitHub release):
   ```bash
   git push -u origin main
   git tag platform-v2.1.0 origin/main && git push origin platform-v2.1.0
   ```
5. Push the jobs repo. This starts its `ci`, and its `deploy` applies the staging project Terraform, deploys staging and runs the job there; that first run downloads the M5 files into the staging landing volume with the token from `supply_chain_staging` (section 5, step 9). Open a pull request from a test branch to watch the checks run:
   ```bash
   cd ../databricks-lakehouse-demo-jobs && git push -u origin main
   ```
6. Release to prod once staging has passed for the commit on the jobs repo's `main`: tag it there. Its `release` workflow checks that staging passed for that exact commit, then applies the prod project Terraform and deploys the bundle to prod, without running the job:
   ```bash
   git tag v0.1.0 origin/main && git push origin v0.1.0
   ```
   Then press **Run pipeline** in the app, or release the first weekly file with `make replay WEEK=1 ENV=prod` (from this repo) and run again.

Secrets and variables the jobs repo's workflows read:

| Name | Kind | Scope | Value |
|---|---|---|---|
| `DATABRICKS_HOST` | Secret | Jobs repo | Same as `.env` |
| `TF_STATE_BUCKET`, `AWS_REGION` | Secret | Jobs repo | Same as `.env` |
| `AWS_ROLE_ARN` | Secret | Jobs repo | Printed by `make tf-aws` |
| `ALERT_EMAIL` | Secret | Jobs repo | Same as `TF_VAR_alert_email`; receives job failure emails |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | Secret | Jobs repo environments `staging` and `prod` | Set by `make sp-secrets TARGETS=github SECRETS_REPO=...`; valid 90 days |
| `APP_APPLICATION_ID` | Variable | Jobs repo | Application ID of `sp_stockout_radar_app`; lets the app run the prod job |

This repo needs no secret: `ci.yml` and `platform-release.yml` use only the job's `GITHUB_TOKEN`.

| Repo | Trigger | Workflow | What happens |
|---|---|---|---|
| This repo | Pull request and push to `main` | `ci.yml` | Jobs `python` (`make check`), `spark` (local Spark tests), `gitleaks`, `terraform` (fmt and validate, all stacks), `frontend` (lint, typecheck, tests); all five are required to merge |
| This repo | Push of a `platform-v*` tag | `platform-release.yml` | Check the tag equals `platform-v` plus the `pyproject.toml` version, run `make check`, build the wheel and attach it to a GitHub release |
| This repo | Called by the jobs repo | `jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml` | Reusable (`workflow_call`, input `platform_version`): the checks, the staging deploy and the prod release of a jobs repo |
| Jobs repo | Pull request and push to `main` | `ci` | Validate the job folders, check `resources/` is current, run the job tests |
| Jobs repo | Push to `main`, or a manual run | `deploy` | Plan the **staging** project Terraform, run the plan guard, apply it, deploy the bundle, run the job and write the context graph, all as the staging service principal; the run must end `SUCCESS` |
| Jobs repo | Push of a `v*` tag, or a manual run with an older tag (rollback) | `release` | Check the tagged commit is on `main` and passed staging, then plan, guard and apply the **prod** project Terraform and deploy the bundle, as the prod service principal (no job run). On GitHub Free, required reviewers on the `prod` environment need a public repository; add one when you make the repository public |

On GitHub, a CI run of this repo takes about 10 minutes: the `spark` job is the longest (10 min 23 s on the v1.0.0 docs PR); `python`, `terraform` and `frontend` take under a minute each.

The jobs repo's deploy applies only the project stack (schemas, volumes, grants) of staging and prod, as that environment's service principal, after the plan guard passes. The bootstrap, AWS and platform stacks, and every dev stack, are applied by a person.

## Environment variables

Defined in `.env` (copied from `.env.example`, never committed).

| Variable | Where to get it |
|---|---|
| `DATABRICKS_HOST` | Workspace URL in the browser address bar |
| `DATABRICKS_CONFIG_PROFILE` | Profile name used in `databricks auth login` (default `stockout-radar`) |
| `DATABRICKS_WAREHOUSE_ID` | `databricks warehouses list -p stockout-radar`, or SQL Warehouses, Connection details, last segment of the HTTP path |
| `DATABRICKS_APP_CLIENT_ID` | Written by `make sp-secrets` (`sp_stockout_radar_app` application ID) |
| `DATABRICKS_APP_CLIENT_SECRET` | Written by `make sp-secrets` |
| `STOCKOUT_RADAR_ENV` | `dev`, `staging` or `prod`; the environment the app reads. Default `prod`, because the app's service principal only has grants in prod |
| `AWS_PROFILE` | Profile name from `aws configure sso` (default `stockout-radar`) |
| `AWS_REGION` | Your choice; default `us-east-1` |
| `TF_STATE_BUCKET` | Printed by `make tf-bootstrap` |
| `TF_VAR_domain` | The data domain in snake_case, the same as `domain` in the jobs repo's `platform.yml`; names the catalogs (`<env>_<domain>`), groups and secret scopes |
| `TF_VAR_project` | The project name in snake_case, the same as `project` in `platform.yml`; names every AWS resource (with dashes), the service principals, the context App and its restart job |
| `TF_VAR_alert_email` | Your email for the budget alert and job failure emails |
| `TF_VAR_github_repository` | `<owner>/<repo>` of your copy of this (platform) repo |
| `TF_VAR_create_github_oidc_provider` | `true`, unless section 4 step 3 found an existing provider |
| `TF_VAR_github_oidc_subject_prefix` | Empty, or the `sub_claim_prefix` from section 8 step 1 when this repo uses immutable OIDC subjects |
| `TF_VAR_github_extra_oidc_subject_prefixes` | Empty, or an HCL list such as `'["repo:<owner>@<owner_id>/<jobs-repo>@<repo_id>"]'` with the `sub_claim_prefix` of each further repository (the jobs repo) whose `staging` and `prod` environments the role must trust |

## Documentation

- `docs/DESIGN.md`: architecture, data model, identities, build plan
- `docs/NAMING.md`: catalog, schema, table, column and identity naming
- `docs/DECISIONS.md`: decision log
- `docs/LIMITATIONS_LOG.md`: Databricks Free Edition limits found and their workarounds
- `docs/RUNBOOK.md`: run, replay, debug, triage, rotate secrets, tear down
- `docs/GOVERNANCE.md`: who can change what in each environment, how it is enforced and how to check it
- `docs/ADDING_A_JOB.md`: how to add or change a job (numbered notebooks and SQL plus `settings.yml`), with the fuel-prices example, in the Databricks workspace UI (a laptop is optional)

## Cost and teardown

| Resource | Expected monthly cost |
|---|---|
| Databricks Free Edition | US$0 (daily fair-use quota) |
| S3 Terraform state | under US$0.01 |
| IAM role, AWS Budget, SNS email | US$0 |
| GitHub Actions | US$0 for public repos |

`make teardown CONFIRM=yes` removes the project, from the outside in. Without `CONFIRM=yes` it only prints what it would destroy. It needs `.env` loaded, like the plan targets. In order, it:

1. destroys the project stack (schemas, volumes, grants) of `prod`, `staging` and `dev`, each with its own state key (`databricks/project/<env>.tfstate`);
2. destroys the AWS role, budget and SNS topic (`infra/aws/main`).

Then it prints what it leaves for you:

- **The bundles (dev, staging and prod).** They live in the jobs repo, and CI deployed staging and prod as the environment's service principal, so the target prints the `databricks bundle destroy -t <env>` commands (run them from the jobs repo, before the project stacks go), with the `--var run_as_application_id=...` they need, instead of running them. The application IDs come from `terraform -chdir=infra/databricks/platform output service_principal_application_ids`.
- **Schemas that still hold tables.** Terraform refuses to destroy them. Run `DROP SCHEMA ... CASCADE` in the SQL editor, then run the target again.
- **The platform stack** (`infra/databricks/platform`) keeps `prevent_destroy` on the catalogs and the starter warehouse, because other projects can share them. Remove those lines (or the resources from state) only if nothing else uses the catalogs.
- **The state bucket** (`stockout-radar-tfstate-<account id>`) is versioned and has `force_destroy = false`: empty all object versions, then `terraform -chdir=infra/aws/bootstrap destroy`.

A Free Edition workspace costs nothing while idle. Delete the GitHub repository if you no longer need it.

## Next steps

- **Run the app on AWS ECS Fargate.** Add a multi-stage Dockerfile (Next.js `standalone` output, non-root user, `/api/health`), publish the image to a registry, and add a Terraform stack for the ECS service, task definition and load balancer. Secrets come from SSM Parameter Store through the task definition. Not deployed by default because it costs about US$25 a month.
- **Lakebase or Delta Sharing** as a serving layer for other applications.
- **Weather as a forecast input** and a measured backtest.

## License

MIT for the code. The M5 data is not included and is subject to the Kaggle competition rules.

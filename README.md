# Databricks Lakehouse Platform

[![CI](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml?query=branch%3Amain)

A general Databricks platform, built entirely as code, that any domain can run its jobs on. It holds no domain of its own: two settings, `domain` and `project`, name everything. The sample domain, `sample_retail` (project `sample_stockout`), shows it working: [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs).

- **Layer catalogs:** `<env>_bronze`, `<env>_silver`, `<env>_gold` and `<env>_ops` for dev, staging and prod: 12 catalogs. One grant on a catalog says who reads which layer ([docs/DESIGN.md](docs/DESIGN.md)).
- **Governance from the UI:** admins manage users, groups and data grants in the Databricks UI, with a persona matrix, exact grants, audit queries and checks. Code holds the robots, their grants, the scopes and the deploy rule ([docs/GOVERNANCE.md](docs/GOVERNANCE.md)).
- **CI/CD:** the jobs repo holds no Databricks secret. A merge deploys staging through this repo's workflows and runs the whole pipeline; a tag deploys exactly that commit to prod after approval, and runs nothing.
- **Infrastructure:** Terraform for Databricks and AWS (state bucket, budget), and a plan guard that refuses deletes, replaces and off-pattern names.
- **Jobs:** serverless Databricks jobs, one per source or mart, generated from job folders of numbered notebook and SQL steps plus a tiny `settings.yml` ([docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md)).
- **Shared code:** the `lakehouse-platform` wheel: quality checks with quarantine, ops tables, run bookkeeping, schema drift and consumer contract checks, the job generator and the job rules.
- **Agent context layer:** an MCP server (`lakehouse-context`) that gives coding agents the rules and the job graph, locally over stdio, as the user.

Two repositories:
- **This repo is the platform:** the wheel, the context server, the Terraform stacks and the workflows (`ci`, `platform-release`, the reusable `jobs-ci`, and `domain-deploy` and `domain-release`, which a jobs repo dispatches). A `platform-v*` tag publishes a release.
- **A jobs repo is a domain:** the jobs (`jobs/<name>/`), the Databricks bundle, the job notebook tests and its own README. It pins a platform release in `platform.yml`.

To run your own domain, make a jobs repo like the sample with your `domain`, `project` and optional `app` and `warehouse_groups` in its `platform.yml`, and point `JOBS_ROOT` (and `JOBS_ROOTS`) at it ([environment variables](#environment-variables)): the Terraform stacks and the plan guard read the domain and project from that file. Derived names (`<env>` is dev, staging or prod):

| Setting | Gives |
|---|---|
| `domain` | schemas `silver.<domain>`, `gold.<domain>`, `ops.<domain>`; groups `<domain>_engineers`, `<domain>_analysts`, `<domain>_viewers`; secret scopes `<domain>_<env>` |
| `project` | robots `sp_<project>_staging`, `sp_<project>_prod` and (if `app` is declared) `sp_<project>_app`; the jobs `<project>_pipeline` and `<project>_context` |
| none (platform) | catalogs `<env>_<layer>`; AWS resources `lakehouse-platform-*` |

The names can't be renamed in place: change a setting only for a new deployment ([docs/NAMING.md](docs/NAMING.md)).

## Quick start

Build the whole platform from an empty workspace and AWS account. The steps are in [docs/RUNBOOK.md](docs/RUNBOOK.md), "Build from scratch"; the sections below explain each one. In short, with the tools installed ([Requirements](#requirements)), both repos cloned side by side and `.env` filled in:

```bash
make setup && make check
set -a; source .env; set +a
make tf-bootstrap     # the state bucket; put its name in .env as TF_STATE_BUCKET
make tf-aws           # the budget
make catalogs         # the twelve catalogs
make tf-domain        # the domain's robots, grants and scopes
make tf-shared        # the warehouse access list
```

Then register the domain in GitHub, run the generated `resources/dev_house.sql` once, deploy dev, merge for staging and tag for prod (sections 5 and 6).

## Architecture

What the platform runs, in each of the three environments (a consumer app, if a domain has one, reads the marts' views as its own robot):

```mermaid
flowchart LR
  subgraph SRC[Sources]
    S1[source jobs<br/>files, APIs]
  end
  KEY[(secret scope<br/>domain_env)] -. source keys .-> S1
  subgraph CAT["Unity Catalog, per environment (dev, staging, prod)"]
    B["env_bronze.&lt;source job&gt;<br/>landing volume, append-only"]
    S["env_silver.&lt;domain&gt;<br/>dedupe, MERGE, rules"]
    G["env_gold.&lt;domain&gt; (dimensions)<br/>env_gold.&lt;mart job&gt; (facts, vw_* views)"]
    O["env_ops.&lt;domain&gt;<br/>runs, quality, quarantine,<br/>drift and contract checks, context graph"]
  end
  AG[coding agents<br/>MCP, local: rules + job graph]
  S1 --> B --> S --> G
  S -. rule failures .-> O
  O --> AG
  TF[Terraform<br/>catalogs, warehouse list,<br/>robots, grants, scopes] -.-> CAT
  subgraph CICD[GitHub Actions, in this repo]
    PR[jobs repo PR: checks] --> STG[merge: deploy + full run in staging,<br/>green only on SUCCESS] --> PRD[v* tag on that commit:<br/>approval, deploy prod]
  end
```

The jobs repo deploys one orchestrator job that runs one job per source and per mart, in order. It ends with `dq_checks`, which runs even when an earlier job failed:
- quality rules of the run;
- a schema drift check: every table in the environment matches the `CREATE` in code;
- a consumer contract check: the columns the consumers read still exist with their types.

## Governance at a glance

| Area | How it works here |
|---|---|
| Environments | Four layer catalogs per environment: `<env>_bronze`, `<env>_silver`, `<env>_gold`, `<env>_ops` |
| Identities | Robots `sp_<project>_staging` and `sp_<project>_prod` run the jobs; `sp_<project>_app` reads the marts it names. People are in the groups `<domain>_engineers`, `_analysts`, `_viewers`, managed in the UI |
| Access | Four personas. Engineers: all privileges on dev, read on staging and prod. Analysts: read on `prod_gold`. Viewers: the marts' views. Admins bypass the model, so persona tests use two test users ([docs/GOVERNANCE.md](docs/GOVERNANCE.md)) |
| Secrets | One scope per environment (`<domain>_dev`, `_staging`, `_prod`). Engineers write dev; each robot reads its own scope; only admins write staging and prod |
| Promotion | A PR runs the checks. A merge deploys staging and runs the whole pipeline, green only on `SUCCESS`. A `v*` tag on a commit that passed staging deploys prod after approval. Nobody edits staging or prod by hand |
| Guardrails | A Terraform plan guard ([scripts/plan_guard.py](scripts/plan_guard.py)), a static allow-list check before any credential exists ([scripts/bundle_guard.py](scripts/bundle_guard.py)), CODEOWNERS enforced by a test, schema drift and contract checks, quarantine, gitleaks |
| AI agents | Rules live in [AGENTS.md](AGENTS.md) and [.claude/settings.json](.claude/settings.json). The permission rules deny agents Terraform applies and state changes, secret creation, force pushes and pushes to `main` |

The full model, and how each rule is enforced, is in [docs/GOVERNANCE.md](docs/GOVERNANCE.md).

## Where to look

| Topic | Paths |
|---|---|
| The sample domain: its data, jobs and app | The [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) and its README |
| Job design and its cost | The measured job-split trade-off, DECISIONS #62 in [docs/DECISIONS.md](docs/DECISIONS.md); the Free Edition limits in [docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md) |
| CI/CD across dev, staging and prod | [.github/workflows/](.github/workflows/) (`ci.yml`, `platform-release.yml`, the reusable `jobs-ci.yml` and the dispatched `domain-deploy.yml` and `domain-release.yml`; the jobs repo's `ci.yml`, `deploy.yml` and `release.yml` call or dispatch them), [docs/GOVERNANCE.md](docs/GOVERNANCE.md), [scripts/plan_guard.py](scripts/plan_guard.py) |
| Terraform | [infra/aws/bootstrap](infra/aws/bootstrap), [infra/aws/main](infra/aws/main), [infra/databricks/shared](infra/databricks/shared) (catalogs, warehouse list), [infra/databricks/domain](infra/databricks/domain) (one domain: robots, grants, scopes; read from the jobs repo's `platform.yml`) |
| Unity Catalog and access control | [docs/GOVERNANCE.md](docs/GOVERNANCE.md), [infra/databricks/shared](infra/databricks/shared), [infra/databricks/domain](infra/databricks/domain) |
| Data quality and monitoring | [lakehouse/quality](lakehouse/quality), [lakehouse/runtime](lakehouse/runtime), the `ops` schema, and the `dq_checks` task in [lakehouse/tasks](lakehouse/tasks) |
| Adding or changing a job in the workspace UI | [docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md) (the job itself goes into the jobs repo) |
| The agent context layer | [lakehouse/context](lakehouse/context) and [the section below](#agents-the-context-server) |
| How it got here | The simple-jobs design, where engineers write only PySpark and SQL ([spec](docs/superpowers/specs/2026-11-30-simple-jobs-design.md), [plan](docs/superpowers/plans/2026-11-30-simple-jobs.md)), and the platform v3 design ([spec](docs/superpowers/specs/2026-12-05-platform-v3-design.md)) |

## Constraints and trade-offs

- **Databricks Free Edition:** serverless only, one small SQL warehouse, at most 5 concurrent job tasks, a daily compute quota, no account console. The design and the job split follow these limits ([docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md)).
- **AWS costs cents a month:** an S3 bucket for Terraform state, a budget with SNS email. Nothing is billed by the hour.
- **Simulated data is labeled:** a domain's simulated tables are `sim_` tables with `data_source = 'SIMULATED'`.
- This is a personal portfolio project, not production software.

## Repository layout

| Folder | What it holds |
|---|---|
| `lakehouse/` | The shared platform the notebooks import: `config`, `quality` (the `check` helper and the ops tables), `runtime` (`log_run`), `tasks` (table discovery, the `dq_checks` task), `validate` and `context` (the job rules and the graph, with the agent server `lakehouse-context`) and `generate` (the job files) |
| `.github/workflows/` | `ci.yml`, `platform-release.yml` (publishes the wheel on a `platform-v*` tag), the reusable `jobs-ci.yml`, and `domain-deploy.yml` and `domain-release.yml`, which the jobs repo dispatches |
| `infra/`, `frontend/`, `scripts/`, `tests/`, `docs/` | Terraform, the example domain's Next.js app (moving to the jobs repo), laptop scripts, cross-module tests (with two tiny fixture job folders), documentation |

There are no jobs, `databricks.yml` or `resources/` here: they live in the jobs repo (`jobs/<name>/`, the bundle, the generated job files, the job notebook tests). Python is built as one wheel with the `lakehouse` package; the jobs repo syncs its job folders to the workspace and the wheel tasks read them through `--jobs-dir` (`docs/DECISIONS.md`, #61, #78, #80, #82, #86).

## Requirements

| Tool | Version | Used for |
|---|---|---|
| git | any recent | Source control |
| make | any recent | Runs every project command (macOS: included with the Xcode command line tools) |
| Python | 3.12 | Pipeline code (same version as Databricks serverless) |
| uv | 0.13 or later | Python environments and packages; also runs pre-commit (`uvx`) |
| Node.js + npm | 24 or later | The example domain's app (`frontend/`, moving to the jobs repo) |
| `libatomic1` | any | Linux only: Node needs it on minimal Ubuntu |
| Terraform | 1.17.x (the stacks require 1.10 or later; CI uses 1.17.2) | Databricks and AWS infrastructure (needs S3 native state locking) |
| Databricks CLI | 1.28 or later (CI uses 1.28.0) | Login, bundle deploy and run (in the jobs repo) |
| AWS CLI | v2 | Terraform state and budget |
| `jq` | any | Reading Terraform outputs in the GitHub setup commands |
| gitleaks | 8.x | Secret scanning; the pre-commit hook that `make setup` installs calls it |
| GitHub CLI (`gh`) | 2.x | Repo, environments and secrets (section 6) |
| Java | 17 | Local PySpark tests only (`make test-spark`) |

`make setup` installs the pre-commit hooks (through `uvx` when pre-commit is not installed) and the frontend packages. It does not install gitleaks; install it before your first commit.

Accounts: a [Databricks Free Edition](https://www.databricks.com/learn/free-edition) workspace, an AWS account (expected cost about US$0 a month), a GitHub account (and an account for each source your jobs download from).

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
make setup                # Python env, pre-commit hooks, frontend packages (until the app moves out)
make check                # lint, import rules, dead-code check, unit tests (a few seconds)
git clone https://github.com/<owner>/databricks-lakehouse-demo-jobs.git ../databricks-lakehouse-demo-jobs   # the jobs, next to this repo
```

Fill in `TF_VAR_platform_name` (keep `lakehouse_platform`), `TF_VAR_github_repository` (`<owner>/<repo>` of your copy), `TF_VAR_alert_email` and `AWS_REGION` now. The domain and project come from your jobs repo's `platform.yml`. Every other variable is filled in by a later step; the [table below](#environment-variables) says where each value comes from.

`make` never reads `.env`. Load it into every new shell before running a project command, and again after you edit it:

```bash
set -a; source .env; set +a
```

Targets that need a value fail with `<NAME> is empty. Load .env first`.


### 3. AWS

1. Create an AWS account and enable MFA on the root user. Don't create root access keys.
2. Create an admin identity for the CLI and log in:
   - Enable IAM Identity Center.
   - Add a user.
   - Create a permission set from the `AdministratorAccess` policy.
   - Assign the user and the permission set to your AWS account.
   ```bash
   aws configure sso --profile <profile> --use-device-code
   aws sts get-caller-identity --profile <profile>
   ```
   `configure sso` asks for the access-portal URL (shown in the Identity Center settings), the Identity Center region, the account and the permission set. `--use-device-code` prints a URL and a code instead of opening a browser, which also works over SSH and in WSL. When the session expires, log in again with `aws sso login --profile <profile> --use-device-code`.
3. Set `AWS_PROFILE` (the profile name above) in `.env`.
4. Create the Terraform state bucket (it plans, runs the plan guard, then applies). Copy the printed bucket name into `.env` as `TF_STATE_BUCKET` and load `.env` again:
   ```bash
   set -a; source .env; set +a
   make tf-bootstrap
   ```
   Keep `infra/aws/bootstrap/terraform.tfstate`: it is the local (gitignored) state of the bucket itself.
5. Create the US$1 budget alert. AWS emails you a subscription confirmation for the budget alerts: confirm it. CI runs no Terraform, so there is no GitHub role.
   ```bash
   make tf-aws
   ```
6. In the Billing console, open **Cost allocation tags** and activate the `Project` tag. It shows up after step 5 and can take up to 24 hours. The budget counts only resources tagged `Project=<project with dashes>`, so it stays silent until the tag is active.


### 4. Databricks

1. Sign up for [Free Edition](https://www.databricks.com/learn/free-edition). Choose **Free Edition**, not the free trial.
2. Copy the workspace URL from the browser address bar into `.env` as `DATABRICKS_HOST` (`https://<your-workspace>.cloud.databricks.com`).
3. Log in with the CLI (OAuth, no token needed). The profile name must match `DATABRICKS_CONFIG_PROFILE` in `.env`:
   ```bash
   set -a; source .env; set +a
   databricks auth login --host "$DATABRICKS_HOST" --profile <profile>
   databricks current-user me -p <profile>
   ```
   If it fails with `state mismatch`, close old login tabs and run it again with `BROWSER=echo`, then open the printed URL in a private window.
4. Copy the SQL warehouse ID into `.env` as `DATABRICKS_WAREHOUSE_ID` (Free Edition has one warehouse):
   ```bash
   databricks warehouses list -p <profile>
   ```
5. Create the three account groups in the workspace UI: **Settings**, **Identity and access**, **Groups**, **Add group**. Name them `<domain>_engineers`, `<domain>_analysts` and `<domain>_viewers`. Add people from each group's Members tab ([docs/GOVERNANCE.md](docs/GOVERNANCE.md), "UI steps"). Unity Catalog accepts only account groups, and on Free Edition Terraform can create only workspace-local ones, so the UI is the only way.
6. Create the twelve catalogs, then the domain and shared stacks. They need the state bucket from section 3, and the jobs repo next to this one (section 2).
   ```bash
   set -a; source .env; set +a
   make catalogs         # creates the twelve <env>_<bronze|silver|gold|ops> catalogs with SQL
   make tf-domain        # the domain's service principals, catalog grants and secret scopes (JOBS_ROOT)
   make tf-shared        # imports the catalogs and the warehouse, and sets the warehouse access list (JOBS_ROOTS)
   ```
   `make catalogs` comes first because Free Edition's catalogs API cannot create catalogs on Default Storage, while SQL can; Terraform then adopts the existing catalogs with `import` blocks and manages them from then on. Each apply target plans and runs the plan guard before it applies; `make tf-domain` prints the service principal application IDs. Run `make tf-plan-shared` afterwards: the second plan must say `No changes.` That means the workspace matches the code and nothing drifted.
7. Create the service principal OAuth secrets. Without a GitHub repository yet, write only the app's secret to `.env`:
   ```bash
   make sp-secrets TARGETS=env
   set -a; source .env; set +a
   ```
   Secrets last 90 days and are never printed. Every run creates a new secret (the old ones expire on their own), so run it again to rotate.
8. Plan the domain stack once more: it must say `No changes.` Its schemas and volumes are not Terraform's: the jobs repo's bundle deploys them with the jobs.
   ```bash
   make tf-plan-domain     # No changes.
   ```
9. Put each source's API key, if a job needs one, into the three secret scopes `<domain>_dev`, `<domain>_staging` and `<domain>_prod` (Terraform created the scopes and their access, never a value). Keys never go through `.env`: write them from a scratch notebook in the workspace, as `docs/RUNBOOK.md` ("Set or rotate a source API key") describes. Your jobs repo's README says which keys its jobs read.
10. Optional check that the app's service principal works (it prints the principal's name, then the prod schemas):
   ```bash
   set -a; source .env; set +a
   env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
     databricks current-user me -o json | jq -r .displayName
   env -u DATABRICKS_CONFIG_PROFILE DATABRICKS_CLIENT_ID="$DATABRICKS_APP_CLIENT_ID" DATABRICKS_CLIENT_SECRET="$DATABRICKS_APP_CLIENT_SECRET" \
     databricks api post /api/2.0/sql/statements \
     --json "{\"warehouse_id\":\"$DATABRICKS_WAREHOUSE_ID\",\"statement\":\"SHOW SCHEMAS IN prod_<domain>\",\"wait_timeout\":\"30s\"}" \
     | jq '.status.state, .result.data_array'
   ```


### 5. First run in dev

The jobs and their bundle are in the jobs repo. Run these from it (cloned next to this repo in section 2), with the platform release it pins in `platform.yml`; its README says which source keys and first-run steps its jobs need:

```bash
set -a; source .env; set +a
cd ../databricks-lakehouse-demo-jobs
PLATFORM_VERSION=$(sed -n 's/^version: //p' platform.yml)
databricks bundle deploy -t dev --var notification_email="$TF_VAR_alert_email" --var platform_version="$PLATFORM_VERSION"
databricks bundle run -t dev --var notification_email="$TF_VAR_alert_email" --var platform_version="$PLATFORM_VERSION" <project>_pipeline
cd ../databricks-lakehouse-demo
```

`<project>_pipeline` is the orchestrator: it runs one job per source and mart in order and ends with the `dq_checks` task, which runs even if an earlier job failed. The orchestrator passes its run id and `as_of_date` to every child job, so the whole run records under one run id. A child job can also be run alone (`databricks bundle run -t dev <job>`, from the jobs repo).

The bundle deploys to `dev` from a laptop only; staging and prod are deployed by the jobs repo's CI (section 6).

`databricks bundle run` can keep waiting after the job has ended. Watch the run in the workspace (**Jobs & Pipelines**, the job `[dev <your user>] <project>_pipeline`), or check it from another shell with `databricks jobs get-run <run-id> -p <profile>` (the run ID is in the URL that `bundle run` prints). Stop the waiting command once the run shows a final state.

A green run means `dq_checks` passed: no quality rule failed, every table has the columns the code declares and the views the consumers read still have the columns they rely on.

### Agents: the context server

Coding agents (Claude Code, Cursor, VS Code) can ask the repo's rules and the table graph through an MCP server, instead of reading every file. It gives them:

- the rules a job must follow, with ids and fixes (`get_rules`), and `validate` on the files they wrote;
- `scaffold_job`, the files of a new job that already pass `validate`;
- `lineage`, `job_info`, `describe_table`, `job_status` and `explain_failure`: who owns, writes and reads a table, its columns and row count, and the latest runs and failed rules.

The config files `.mcp.json` (Claude Code), `.cursor/mcp.json` and `.vscode/mcp.json` are in both repos. In the jobs repo, where the jobs are written, each starts the server from the pinned platform wheel; here, each starts `uv run --extra context lakehouse-context --domain ${LAKEHOUSE_DOMAIN}` from source, for work on the server itself, so set `LAKEHOUSE_DOMAIN` (it is in `.env.example`). To connect (in the jobs repo for job work): run `databricks auth login` for your profile, set `DATABRICKS_CONFIG_PROFILE` (and `DATABRICKS_WAREHOUSE_ID` if the workspace has more than one SQL warehouse), open the repo in the agent and approve the server. The agent should call `start_here` first.

It reads `staging` as you, with your own grants (the graph comes from `staging_ops.<domain>.context_*`, written by every staging deploy), and merges the `jobs/` folder of your working copy (the jobs repo) over it, so a job you have not merged yet shows up. Without a login it still starts: the rules, `validate`, `scaffold_job` and the working copy's graph work, and the tools that read the warehouse say to log in. It refuses to start when it is older than the minimum version staging stores.

### 6. GitHub and CI/CD

Do this after sections 1 to 5. Commands run from this repository's root with `gh` logged in (`gh auth login`) and `.env` loaded. Terraform outputs need your AWS session (`aws sso login`).

Two repositories take part. **This repo runs every deploy:** its `domain-deploy.yml` and `domain-release.yml` hold the `<domain>-staging` and `<domain>-prod` environments with the robots' secrets, and it publishes the `platform-v*` releases. **The jobs repo holds no Databricks secret:** its `deploy.yml` and `release.yml` dispatch those workflows with the repo and the commit or tag.

1. Register the domain (environments, secrets, the prod reviewer, the `DOMAIN_REPOS` variable and the jobs repo's `dispatch` environment): follow [docs/RUNBOOK.md](docs/RUNBOOK.md), "Register a domain".
2. Push this repo. This starts `ci.yml`. Then publish the platform release the jobs repo pins (the version in `pyproject.toml`; `platform-release.yml` builds the wheel and attaches it to a GitHub release):
   ```bash
   git push -u origin main
   git tag platform-v<version> origin/main && git push origin platform-v<version>
   ```
3. Push the jobs repo. Its `ci` checks the job folders, and its `deploy` dispatches `domain-deploy.yml`, which deploys staging and runs the job there; that first run reads any source keys from the `<domain>_staging` scope (section 4, step 9).
4. Release to prod once staging has passed for the commit on the jobs repo's `main`: tag it there. Its `release` dispatches `domain-release.yml`, which checks that staging passed for that exact commit, waits for the reviewer and deploys the bundle to prod, without running the job:
   ```bash
   git tag v0.1.0 origin/main && git push origin v0.1.0
   ```
   Then start the prod job from the Jobs page, or from a consumer app that has `CAN_MANAGE_RUN` on it.

Secrets and variables, in this repo (see the RUNBOOK for the commands):

| Name | Kind | Scope | Value |
|---|---|---|---|
| `DATABRICKS_HOST`, `ALERT_EMAIL` | Secret | Environments `<domain>-staging` and `<domain>-prod` | Workspace URL; the address that receives job failure emails |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | Secret | Environments `<domain>-staging` and `<domain>-prod` | Set by `make sp-secrets TARGETS=github`; valid 90 days |
| `DOMAIN_REPOS` | Variable | This repo | JSON object `{"<owner>/<jobs repo>": "<domain>"}` |
| `PLATFORM_DISPATCH_TOKEN` | Secret | Jobs repo, environment `dispatch` | Fine-grained token for this repo only (Actions: read and write) |

| Repo | Trigger | Workflow | What happens |
|---|---|---|---|
| This repo | Pull request and push to `main` | `ci.yml` | Jobs `python` (`make check`), `spark` (local Spark tests), `gitleaks`, `terraform` (fmt and validate, all stacks), `frontend` (lint, typecheck, tests; leaves with the app), `actionlint` |
| This repo | Push of a `platform-v*` tag | `platform-release.yml` | Check the tag equals `platform-v` plus the `pyproject.toml` version, run `make check`, build the wheel and attach it to a GitHub release |
| This repo | Called by the jobs repo | `jobs-ci.yml` | Reusable (`workflow_call`, input `platform_ref`): validate the job folders, check `resources/` is current, check the bundle against the allow-list, run the job tests; no secret |
| This repo | Dispatched by the jobs repo (`repo`, `sha`) | `domain-deploy.yml` | Job `checks` (no environment): sha on `main`, registered domain, validate, generate with no diff, bundle allow-list. Job `staging`: deploy the bundle as the staging robot, run the pipeline for the commit (must end `SUCCESS`), then the context job |
| This repo | Dispatched by the jobs repo (`repo`, `tag`) | `domain-release.yml` | Job `checks`: the tag is on `main`, same static checks. Job `verify`: staging passed for that commit. Job `deploy` (the `<domain>-prod` reviewer approves): deploy the bundle to prod, run nothing |
| Jobs repo | Pull request and push to `main` | `ci` | Calls `jobs-ci.yml` |
| Jobs repo | Push to `main`, or a manual run | `deploy` | Dispatches `domain-deploy.yml` for the commit |
| Jobs repo | Push of a `v*` tag, or a manual run with an older tag (rollback) | `release` | Dispatches `domain-release.yml` for the tag |

On GitHub, a CI run of this repo takes about 10 minutes: the `spark` job is the longest (10 min 23 s on the v1.0.0 docs PR); `python`, `terraform` and `frontend` take under a minute each.

The jobs repo's deploy applies only the project stack (schemas, volumes, grants) of staging and prod, as that environment's service principal, after the plan guard passes. The bootstrap, AWS and platform stacks, and every dev stack, are applied by a person.

## Environment variables

Defined in `.env` (copied from `.env.example`, never committed).

| Variable | Where to get it |
|---|---|
| `DATABRICKS_HOST` | Workspace URL in the browser address bar |
| `DATABRICKS_CONFIG_PROFILE` | Profile name you chose in `databricks auth login --profile <name>` |
| `DATABRICKS_WAREHOUSE_ID` | `databricks warehouses list -p <profile>`, or SQL Warehouses, Connection details, last segment of the HTTP path |
| `DATABRICKS_APP_CLIENT_ID` | Written by `make sp-secrets` (`sp_<project>_app` application ID) |
| `DATABRICKS_APP_CLIENT_SECRET` | Written by `make sp-secrets` |
| `STOCKOUT_RADAR_ENV` | Read only by `frontend/`, the example domain's app, which is moving to the jobs repo. `dev`, `staging` or `prod`; default `prod` |
| `AWS_PROFILE` | Profile name you chose in `aws configure sso --profile <name>` |
| `AWS_REGION` | Your choice; default `us-east-1` |
| `TF_STATE_BUCKET` | Printed by `make tf-bootstrap` |
| `LAKEHOUSE_DOMAIN` | The `domain` in your jobs repo's `platform.yml`; the context server reads it, and so do this repo's MCP config files |
| `TF_VAR_platform_name` | `lakehouse_platform`; the AWS stacks name every resource `lakehouse-platform-*` and tag it `Project=lakehouse-platform` |
| `JOBS_ROOTS` | Empty (then `JOBS_ROOT`, default `../databricks-lakehouse-demo-jobs`), or every domain's jobs repo, comma-separated, for `make tf-plan-shared` |
| `TF_VAR_extra_warehouse_principals` | Empty, or an HCL list of application IDs such as `'["<id>"]'` that keep `CAN_USE` on the warehouse (service principals no domain stack manages) |
| `TF_VAR_alert_email` | Your email for the budget alert and job failure emails |
| `TF_VAR_github_repository` | `<owner>/<repo>` of your copy of this (platform) repo; the `Repo` tag of AWS resources |

## Documentation

- `docs/DESIGN.md`: the layout and why, the job contract, governance, infrastructure, CI/CD, and how I would explain each choice
- `docs/NAMING.md`: catalog, schema, table, column and identity naming
- `docs/DECISIONS.md`: decision log
- `docs/LIMITATIONS_LOG.md`: Databricks Free Edition limits found and their workarounds
- `docs/RUNBOOK.md`: build from scratch, run, release, register a domain, drift exercise, rotate secrets, the record of the v2 teardown
- `docs/GOVERNANCE.md`: who can change what in each environment, how it is enforced and how to check it
- `docs/ADDING_A_JOB.md`: how to add or change a job (numbered notebooks and SQL plus `settings.yml`), with a worked example, in the Databricks workspace UI (a laptop is optional)

## Cost and teardown

| Resource | Expected monthly cost |
|---|---|
| Databricks Free Edition | US$0 (daily fair-use quota) |
| S3 Terraform state | under US$0.01 |
| AWS Budget, SNS email | US$0 |
| GitHub Actions | US$0 for public repos |

`make teardown CONFIRM=yes` removes one domain and the AWS budget, from the outside in. Without `CONFIRM=yes` it only prints what it would destroy. It needs `.env` loaded, like the plan targets. In order, it:

1. destroys the domain stack of `JOBS_ROOT` (its service principals, catalog grants and secret scopes; state `databricks/domains/<domain>.tfstate`);
2. destroys the budget and SNS topic (`infra/aws/main`).

It leaves:

- **The bundles (dev, staging and prod).** They live in the jobs repo: run `databricks bundle destroy` there for each target first, with the variables its deploy passed. The bundle destroy removes the schemas and volumes it deployed.
- **The shared stack** (`infra/databricks/shared`) keeps `prevent_destroy` on the catalogs and the starter warehouse, because every domain shares them.
- **The state bucket** (`lakehouse-platform-tfstate-<account id>`) is versioned and has `force_destroy = false`: empty all object versions, then `terraform -chdir=infra/aws/bootstrap destroy`.

A Free Edition workspace costs nothing while idle. Delete the GitHub repository if you no longer need it.

## Roadmap

What is built is what the docs describe. What's next:
- **Multiple workspaces.** One workspace per environment, with catalog bindings. The setup is code in `infra/databricks/account`; it is validated and never applied, because Free Edition has no account console.
- **Federation on a paid tier.** Workload identity federation would let the jobs repo deploy without a dispatch token, and let CI run Terraform with short-lived credentials.
- **The consumer app moves to the jobs repo** on the new names, with its robot and grants.
- **A second domain** on the same platform: a new jobs repo with its own `platform.yml`, one more domain stack, and the shared stack planned with both in `JOBS_ROOTS`.

Not planned: streaming (the platform is batch) and any data source of its own: sources belong to a domain.

## License

MIT for the code. A domain's data is not included and is subject to its sources' terms.

# Databricks Lakehouse Platform

[![CI](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/VitorHaubold/databricks-lakehouse-demo/actions/workflows/ci.yml?query=branch%3Amain)

A general Databricks platform, built entirely as code, that any domain can run its jobs on. It holds no domain of its own: two settings, `domain` and `project`, name everything.
- **Infrastructure:** Terraform for Databricks and AWS (state bucket, GitHub OIDC role, budget), a plan guard that refuses deletes, replaces and off-pattern names, and GitHub Actions for CI/CD.
- **Governance:** Unity Catalog with one catalog per environment (dev, staging, prod), schema-level grants, groups, service principals and secret scopes, all defined in code ([docs/GOVERNANCE.md](docs/GOVERNANCE.md)).
- **Compute:** serverless Databricks jobs, one per source or mart, generated from job folders of numbered notebook and SQL steps plus a tiny `settings.yml` ([docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md)).
- **Shared code:** the `lakehouse-platform` wheel: quality checks with quarantine, ops tables, run bookkeeping, schema drift and consumer contract checks, the job generator and the job rules.
- **Agent context layer:** an MCP server (`lakehouse-context`) that gives coding agents the rules and the job graph, locally or as a Databricks App with a call log.
- **Documentation:** design, naming, decisions, limits, runbook and governance in [docs/](docs/).

This is a live project, in two repositories:
- **This repo is the platform:** the wheel, the context server, the Terraform stacks and the reusable CI/CD workflows. A `platform-v*` tag publishes a release.
- **A jobs repo is a domain.** [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) is the example domain (a supply chain lakehouse): it holds the jobs (`jobs/<name>/`), the Databricks bundle, the job notebook tests and its own README with the data, the story and the consumer app. It pins a platform release in `platform.yml` and calls this repo's reusable workflows: every merge to its `main` deploys and runs staging, and a `v*` tag on a commit that passed staging deploys prod.

To run your own domain, make a jobs repo like it with your `domain`, `project` and `marts` in its `platform.yml`, and set `TF_VAR_domain` and `TF_VAR_project` in this repo's `.env` to the same values (the [table below](#environment-variables)). Derived names (`<env>` is dev, staging or prod):

| Setting | Gives |
|---|---|
| `domain` | catalogs `<env>_<domain>`, groups `<domain>_engineers` and `<domain>_analysts`, secret scopes `<domain>_<env>` |
| `project` | service principals `sp_<project>_staging`, `sp_<project>_prod` and `sp_<project>_app`; AWS resources `<project with dashes>-*` and the tag `Project=<project with dashes>`; the jobs `<project>_pipeline`, `<project>_context` and `<project>_context_app_restart`; the App `mcp-<project with dashes>-context` |
| `marts` | one gold schema per mart, in `platform.yml` of the jobs repo |

The names cannot be renamed in place: change a setting only for a new deployment ([docs/NAMING.md](docs/NAMING.md), DECISIONS #92 and #93).

## Architecture

What the platform runs, in each of the three environments:

```mermaid
flowchart LR
  subgraph SRC[Sources]
    S1[source jobs<br/>files, APIs]
  end
  KEY[(secret scope<br/>domain_env)] -. source keys .-> S1
  subgraph CAT["Unity Catalog · dev_ / staging_ / prod_ + domain"]
    L[landing<br/>one volume per source]
    B[bronze<br/>append-only, each file loaded once]
    S[silver<br/>dedupe + MERGE + rules]
    C[conformed<br/>shared dimensions]
    M[mart schemas<br/>facts + vw_* views]
    O[ops<br/>runs, quality, quarantine,<br/>reconciliation, drift + contract checks,<br/>context graph]
  end
  APP[consumer app<br/>app service principal, read-only]
  AG[coding agents<br/>MCP: rules + job graph]
  S1 --> L --> B --> S --> C --> M
  S -. rule failures .-> O
  M -- vw_* views --> APP
  O --> AG
  TF[Terraform<br/>catalogs, schemas, volumes, grants,<br/>service principals, secret scopes] -.-> CAT
  subgraph CICD[GitHub Actions]
    PR[jobs repo PR: checks] --> STG[merge: deploy + full run in staging,<br/>green only on SUCCESS] --> PRD[v* tag on that commit:<br/>deploy prod]
  end
```

The jobs repo deploys one orchestrator job that runs one job per source and per mart, in order. It ends with `dq_checks`, which runs even when an earlier job failed:
- quality rules of the run;
- a schema drift check: every table in the environment matches the `CREATE` in code;
- a consumer contract check: the columns the consumers read still exist with their types.

## Governance at a glance

| Area | How it works here |
|---|---|
| Environments | Three catalogs, `dev_<domain>`, `staging_<domain>` and `prod_<domain>`, each with the same schemas (`landing`, `bronze`, `silver`, `conformed`, `gold`, `ops`, and one per mart) |
| Identities | `sp_<project>_staging` and `sp_<project>_prod` run the jobs. `sp_<project>_app` only reads prod. The groups `<domain>_engineers` and `<domain>_analysts` |
| Access | Engineers: all privileges on dev, read on staging and prod. Each environment's service principal: what the pipeline needs, per schema. Analysts: read on prod's conformed dimensions and marts. The app: read on the marts and `ops` only ([infra/databricks/platform](infra/databricks/platform), [infra/databricks/project](infra/databricks/project)) |
| Secrets | One scope per environment (`<domain>_dev`, `<domain>_staging`, `<domain>_prod`). Engineers write dev. Each service principal reads its own environment's scope. Only admins write staging and prod. Source API keys never touch a laptop `.env` |
| Promotion | A PR runs the checks. A merge deploys staging and runs the whole pipeline there, green only on `SUCCESS`. A `v*` tag on a commit that passed staging deploys prod. Nobody edits staging or prod by hand |
| Guardrails | A Terraform plan guard ([scripts/plan_guard.py](scripts/plan_guard.py)) refuses deletes, replacements and off-pattern names. CODEOWNERS is enforced by a test. Also: schema drift and consumer contract checks, reconciliation, quarantine, gitleaks in pre-commit and CI |
| AI agents | Rules for humans and agents live in [AGENTS.md](AGENTS.md) and [.claude/settings.json](.claude/settings.json). The repo's permission rules deny agents Terraform applies and state changes, secret creation, force pushes and pushes to `main`, and deploying staging or prod |

The full model, and how each rule is enforced, is in [docs/GOVERNANCE.md](docs/GOVERNANCE.md).

## Where to look

| Topic | Paths |
|---|---|
| The example domain: its story, data, jobs and app | The [jobs repo](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) and its README |
| Job design and its cost | The measured job-split trade-off, DECISIONS #62 in [docs/DECISIONS.md](docs/DECISIONS.md); the Free Edition limits in [docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md) |
| CI/CD across dev, staging and prod | [.github/workflows/](.github/workflows/) (`ci.yml`, `platform-release.yml` and the reusable `jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml`; the jobs repo's `deploy.yml` and `release.yml` call them), [docs/GOVERNANCE.md](docs/GOVERNANCE.md), [scripts/plan_guard.py](scripts/plan_guard.py) |
| Terraform across environments | [infra/aws/bootstrap](infra/aws/bootstrap), [infra/aws/main](infra/aws/main), [infra/databricks/platform](infra/databricks/platform), and [infra/databricks/project](infra/databricks/project), whose schemas (from `marts`), volumes and grants are derived from the jobs repo's `platform.yml` and `jobs/` folders (`JOBS_ROOT`) |
| Unity Catalog and access control | [infra/databricks/platform](infra/databricks/platform) (catalogs, groups, service principals, secret scopes), [infra/databricks/project](infra/databricks/project) (schema grants) |
| Data quality and monitoring | [lakehouse/quality](lakehouse/quality), [lakehouse/runtime](lakehouse/runtime), the `ops` schema, and the `dq_checks` task in [lakehouse/tasks](lakehouse/tasks) |
| Adding or changing a job in the workspace UI | [docs/ADDING_A_JOB.md](docs/ADDING_A_JOB.md) (the job itself goes into the jobs repo) |
| The agent context layer | [lakehouse/context](lakehouse/context) and [the section below](#agents-the-context-server) |
| How it got here | The simple-jobs design, where engineers write only PySpark and SQL ([spec](docs/superpowers/specs/2026-11-30-simple-jobs-design.md), [plan](docs/superpowers/plans/2026-11-30-simple-jobs.md)), and the generic platform design ([spec](docs/superpowers/specs/2026-12-04-generic-platform-design.md)) |

## Constraints and trade-offs

- **Databricks Free Edition:** serverless only, one small SQL warehouse, at most 5 concurrent job tasks, a daily compute quota, no account console. The design and the job split follow these limits ([docs/LIMITATIONS_LOG.md](docs/LIMITATIONS_LOG.md)).
- **AWS costs cents a month:** an S3 bucket for Terraform state, an IAM role for GitHub OIDC, a budget with SNS email. Nothing is billed by the hour.
- **Simulated data is labeled:** a domain's simulated tables are `sim_` tables with `data_source = 'SIMULATED'`.
- This is a personal portfolio project, not production software.

## Repository layout

| Folder | What it holds |
|---|---|
| `lakehouse/` | The shared platform the notebooks import: `config`, `quality` (the `check` helper and the ops tables), `runtime` (`log_run`), `tasks` (table discovery, the `dq_checks` task and the App restart task), `validate` and `context` (the job rules and the graph, with the agent server `lakehouse-context`, its App mode and the `--bridge` client) and `generate` (the job files) |
| `.github/workflows/` | `ci.yml`, `platform-release.yml` (publishes the wheel on a `platform-v*` tag) and the reusable `jobs-ci.yml`, `jobs-deploy.yml`, `jobs-release.yml` that the jobs repo calls |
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
| AWS CLI | v2 | Terraform state, OIDC role, budget |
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

Fill in `TF_VAR_domain` and `TF_VAR_project` (the `domain` and `project` of your jobs repo's `platform.yml`), `TF_VAR_github_repository` (`<owner>/<repo>` of your copy), `TF_VAR_alert_email` and `AWS_REGION` now. The role that CI assumes trusts exactly that repository. Every other variable is filled in by a later step; the [table below](#environment-variables) says where each value comes from.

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
3. Set `AWS_PROFILE` (the profile name above) in `.env`. Check whether the account already has a GitHub OIDC provider; if it does, set `TF_VAR_create_github_oidc_provider=false` in `.env`:
   ```bash
   aws iam list-open-id-connect-providers --profile <profile>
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
   It prints the role ARN, which section 6 needs (it is also `terraform -chdir=infra/aws/main output -raw role_arn`).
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
5. Create the two account groups in the workspace UI: **Settings**, **Identity and access**, **Groups**, **Add group**. Name them `<domain>_engineers` and `<domain>_analysts`, and add yourself to `<domain>_engineers`. Unity Catalog accepts only account groups, and on Free Edition Terraform can create only workspace-local ones, so the UI is the only way (`docs/LIMITATIONS_LOG.md`).
6. Create the three catalogs, then the platform. Both need the state bucket from section 3.
   ```bash
   set -a; source .env; set +a
   make catalogs         # creates dev_, staging_ and prod_<domain> with SQL
   make tf-platform      # imports them, then creates service principals, grants and warehouse permissions
   ```
   `make catalogs` comes first because Free Edition's catalogs API cannot create catalogs on Default Storage, while SQL can; Terraform then adopts the existing catalogs with `import` blocks and manages them from then on. `make tf-platform` plans and runs the plan guard before it applies, and prints the service principal application IDs. Run `make tf-plan-platform` afterwards: the second plan must say `No changes.` That means the workspace matches the code and nothing drifted.
7. Create the service principal OAuth secrets. Without a GitHub repository yet, write only the app's secret to `.env`:
   ```bash
   make sp-secrets TARGETS=env
   set -a; source .env; set +a
   ```
   Secrets last 90 days and are never printed. Every run creates a new secret (the old ones expire on their own), so run it again to rotate.
8. Create this project's schemas, volumes and grants in each environment, then plan once more. The mart schemas come from `marts` in the jobs repo's `platform.yml` and the landing volumes from its `jobs/*/settings.yml`, so it must be checked out next to this repo (section 2); `JOBS_ROOT=<path>` points elsewhere. Once CI is set up, the jobs repo's deploy applies staging and prod itself on every merge and release; applying them by hand here is the one-time bootstrap:
   ```bash
   make tf-project ENV=dev
   make tf-project ENV=staging
   make tf-project ENV=prod
   make tf-plan-project ENV=prod     # No changes.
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

**Through the App (staging).** The same server runs as the Databricks App `mcp-<project with dashes>-context`, restarted every night at 04:00 UTC (a Free Edition App stops after 24 hours), so one version serves everyone and admins can see which tools agents call. It queries staging as its own service principal, not as you, and logs each call (who, which tool, which rules failed; never the files) to `staging_<domain>.ops.context_calls`. Connect with the bridge, which sends your Databricks CLI login to the App:

```bash
APP_URL=$(databricks apps get "mcp-${TF_VAR_project//_/-}-context" -o json | jq -r .url)
uv run --extra context lakehouse-context --bridge "$APP_URL" --profile "$DATABRICKS_CONFIG_PROFILE"
```

In an agent's config file that is the same command (`--bridge <the App url>`, no other options); the jobs repo's config files use the pinned wheel instead of `uv run`. The URL must be an https `*.databricksapps.com` address, because your token goes there. The App's tools do not see your working copy: `validate` takes the files you send, but `lineage` and `job_info` show `main` only. Without the App, the local server above stays the fallback.

It reads `staging` as you, with your own grants (the graph comes from `staging_<domain>.ops.context_*`, written by every staging deploy), and merges the `jobs/` folder of your working copy (the jobs repo) over it, so a job you have not merged yet shows up. Without a login it still starts: the rules, `validate`, `scaffold_job` and the working copy's graph work, and the tools that read the warehouse say to log in. It refuses to start when it is older than the minimum version staging stores.

### 6. GitHub and CI/CD

Do this after sections 1 to 5. Commands run from this repository's root with `gh` logged in (`gh auth login`) and `.env` loaded. Terraform outputs need your AWS session (`aws sso login`).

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
   git tag platform-v<version> origin/main && git push origin platform-v<version>
   ```
5. Push the jobs repo. This starts its `ci`, and its `deploy` applies the staging project Terraform, deploys staging and runs the job there; that first run reads any source keys from the `<domain>_staging` scope (section 4, step 9). Open a pull request from a test branch to watch the checks run:
   ```bash
   cd ../databricks-lakehouse-demo-jobs && git push -u origin main
   ```
6. Release to prod once staging has passed for the commit on the jobs repo's `main`: tag it there. Its `release` workflow checks that staging passed for that exact commit, then applies the prod project Terraform and deploys the bundle to prod, without running the job:
   ```bash
   git tag v0.1.0 origin/main && git push origin v0.1.0
   ```
   Then start the prod job from the Jobs page, or from a consumer app that has `CAN_MANAGE_RUN` on it.

Secrets and variables the jobs repo's workflows read:

| Name | Kind | Scope | Value |
|---|---|---|---|
| `DATABRICKS_HOST` | Secret | Jobs repo | Same as `.env` |
| `TF_STATE_BUCKET`, `AWS_REGION` | Secret | Jobs repo | Same as `.env` |
| `AWS_ROLE_ARN` | Secret | Jobs repo | Printed by `make tf-aws` |
| `ALERT_EMAIL` | Secret | Jobs repo | Same as `TF_VAR_alert_email`; receives job failure emails |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | Secret | Jobs repo environments `staging` and `prod` | Set by `make sp-secrets TARGETS=github SECRETS_REPO=...`; valid 90 days |
| `APP_APPLICATION_ID` | Variable | Jobs repo | Application ID of `sp_<project>_app`; lets a consumer app run the prod job |

This repo needs no secret: `ci.yml` and `platform-release.yml` use only the job's `GITHUB_TOKEN`.

| Repo | Trigger | Workflow | What happens |
|---|---|---|---|
| This repo | Pull request and push to `main` | `ci.yml` | Jobs `python` (`make check`), `spark` (local Spark tests), `gitleaks`, `terraform` (fmt and validate, all stacks), `frontend` (lint, typecheck, tests; leaves with the app); all five are required to merge |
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
| `DATABRICKS_CONFIG_PROFILE` | Profile name you chose in `databricks auth login --profile <name>` |
| `DATABRICKS_WAREHOUSE_ID` | `databricks warehouses list -p <profile>`, or SQL Warehouses, Connection details, last segment of the HTTP path |
| `DATABRICKS_APP_CLIENT_ID` | Written by `make sp-secrets` (`sp_<project>_app` application ID) |
| `DATABRICKS_APP_CLIENT_SECRET` | Written by `make sp-secrets` |
| `STOCKOUT_RADAR_ENV` | Read only by `frontend/`, the example domain's app, which is moving to the jobs repo. `dev`, `staging` or `prod`; default `prod` |
| `AWS_PROFILE` | Profile name you chose in `aws configure sso --profile <name>` |
| `AWS_REGION` | Your choice; default `us-east-1` |
| `TF_STATE_BUCKET` | Printed by `make tf-bootstrap` |
| `LAKEHOUSE_DOMAIN` | The same value as `TF_VAR_domain`; the context server and `lakehouse-validate` read it, and so do this repo's MCP config files |
| `TF_VAR_domain` | The data domain in snake_case, the same as `domain` in the jobs repo's `platform.yml`; names the catalogs (`<env>_<domain>`), groups and secret scopes |
| `TF_VAR_project` | The project name in snake_case, the same as `project` in `platform.yml`; names every AWS resource (with dashes), the service principals, the context App and its restart job |
| `TF_VAR_alert_email` | Your email for the budget alert and job failure emails |
| `TF_VAR_github_repository` | `<owner>/<repo>` of your copy of this (platform) repo |
| `TF_VAR_create_github_oidc_provider` | `true`, unless section 3 step 3 found an existing provider |
| `TF_VAR_github_oidc_subject_prefix` | Empty, or the `sub_claim_prefix` from section 6 step 1 when this repo uses immutable OIDC subjects |
| `TF_VAR_github_extra_oidc_subject_prefixes` | Empty, or an HCL list such as `'["repo:<owner>@<owner_id>/<jobs-repo>@<repo_id>"]'` with the `sub_claim_prefix` of each further repository (the jobs repo) whose `staging` and `prod` environments the role must trust |

## Documentation

- `docs/DESIGN.md`: architecture, identities, infrastructure, the platform code, CI/CD
- `docs/NAMING.md`: catalog, schema, table, column and identity naming
- `docs/DECISIONS.md`: decision log
- `docs/LIMITATIONS_LOG.md`: Databricks Free Edition limits found and their workarounds
- `docs/RUNBOOK.md`: run, replay, debug, triage, rotate secrets, tear down
- `docs/GOVERNANCE.md`: who can change what in each environment, how it is enforced and how to check it
- `docs/ADDING_A_JOB.md`: how to add or change a job (numbered notebooks and SQL plus `settings.yml`), with a fuel-prices example, in the Databricks workspace UI (a laptop is optional)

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
- **The state bucket** (`<project with dashes>-tfstate-<account id>`) is versioned and has `force_destroy = false`: empty all object versions, then `terraform -chdir=infra/aws/bootstrap destroy`.

A Free Edition workspace costs nothing while idle. Delete the GitHub repository if you no longer need it.

## Next steps

- **Lakebase or Delta Sharing** as a serving layer for other applications.
- **A second domain** on the same platform: a new jobs repo with its own `platform.yml`, in a deployment with its own `domain` and `project`.

## License

MIT for the code. A domain's data is not included and is subject to its sources' terms.

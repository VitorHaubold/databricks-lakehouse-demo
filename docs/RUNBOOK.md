# Runbook

How to set up, build, run, release and fix the platform. `<env>` is `dev`, `staging` or `prod`. `<domain>` and `<project>` are the settings in the jobs repo's `platform.yml`; the sample domain is `sample_retail` with the project `sample_stockout`. SQL runs in the workspace SQL editor.

Contents: [Requirements](#requirements), [Environment variables](#environment-variables), [Build from scratch](#build-from-scratch), [Run](#run), [Release to prod and roll back](#release-to-prod-and-roll-back), [Register a domain](#register-a-domain), [GitHub secrets and variables](#github-secrets-and-variables), [Drift exercise](#drift-exercise), [Rotate service principal secrets](#rotate-service-principal-secrets), [Set or rotate a source API key](#set-or-rotate-a-source-api-key), [Cost and teardown](#cost-and-teardown).

The jobs, the bundle and the staging and prod deploys live in the jobs repo (`databricks-lakehouse-demo-jobs`, cloned next to this repo). Every `databricks bundle` command below runs from it, with these variables set once per shell (`$BUNDLE_VARS` expands to the `--var` options; the platform version is the pin in `platform.yml`):

```bash
cd ../databricks-lakehouse-demo-jobs
BUNDLE_VARS="--var notification_email=$TF_VAR_alert_email --var platform_version=$(sed -n 's/^version: //p' platform.yml)"
```

`make` targets (`tf-*`, `catalogs`, `sp-secrets`, `teardown`) run from this repo.

## Requirements

| Tool | Version | Used for |
|---|---|---|
| git, make | any recent | Source control; every project command |
| Python and uv | 3.12; uv 0.13 or later | Pipeline code (the version Databricks serverless runs), environments, pre-commit (`uvx`) |
| Terraform | 1.10 or later (CI uses 1.17.2) | Databricks and AWS infrastructure; needs S3 native state locking |
| Databricks CLI | 1.28 or later (CI uses 1.28.0) | Login, bundle deploy and run |
| AWS CLI | v2 | Terraform state and budget |
| `jq` | any | Reading JSON in the GitHub setup commands |
| gitleaks | 8.x | Secret scanning; the pre-commit hook that `make setup` installs calls it |
| GitHub CLI (`gh`) | 2.x | Environments, secrets and variables |
| Java | 17 | Local PySpark tests only (`make test-spark`) |

Accounts: a [Databricks Free Edition](https://www.databricks.com/learn/free-edition) workspace (choose Free Edition, not the free trial), an AWS account and a GitHub account, plus an account for each source your jobs download from.

Install on macOS (Homebrew):

```bash
brew install git uv terraform awscli openjdk@17 gitleaks gh jq
brew tap databricks/tap && brew install databricks
uv python install 3.12
```

Install on Linux (`sudo` is needed only for the apt-get line):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://raw.githubusercontent.com/databricks/setup-cli/main/install.sh | sh
sudo apt-get install -y make jq openjdk-17-jdk
uv python install 3.12
# Terraform: https://developer.hashicorp.com/terraform/install
# AWS CLI v2: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html
# gitleaks:   https://github.com/gitleaks/gitleaks/releases
# GitHub CLI: https://github.com/cli/cli#installation
```

Open a new shell afterwards so the new commands are on your `PATH`.

## Environment variables

Defined in `.env` (copy `.env.example`; never commit it). `make` never reads `.env`. Load it into every new shell before a project command, and again after you edit it:

```bash
set -a; source .env; set +a
```

A target that needs a missing value fails with `<NAME> is empty. Load .env first`.

| Variable | Where to get it |
|---|---|
| `DATABRICKS_HOST` | Workspace URL in the browser address bar |
| `DATABRICKS_CONFIG_PROFILE` | The profile name you chose in `databricks auth login --profile <name>` |
| `DATABRICKS_WAREHOUSE_ID` | `databricks warehouses list -p <profile>`, or SQL Warehouses, Connection details, last segment of the HTTP path |
| `DATABRICKS_APP_CLIENT_ID`, `DATABRICKS_APP_CLIENT_SECRET` | Optional. Written by `make sp-secrets TARGETS=env` for a domain that declares an `app` in `platform.yml` (`sp_<project>_app`) |
| `AWS_PROFILE` | The profile name you chose in `aws configure sso --profile <name>` |
| `AWS_REGION` | Your choice; default `us-east-1` |
| `TF_STATE_BUCKET` | Printed by `make tf-bootstrap` |
| `TF_VAR_platform_name` | `lakehouse_platform`. The AWS stacks name every resource `lakehouse-platform-*` and tag it `Project=lakehouse-platform` |
| `TF_VAR_alert_email` | Your email, for the budget alert and job failure emails |
| `TF_VAR_github_repository` | `<owner>/<repo>` of your copy of this (platform) repo; the `Repo` tag of AWS resources |
| `JOBS_ROOTS` | Empty (then `JOBS_ROOT`, default `../databricks-lakehouse-demo-jobs`), or every domain's jobs repo, comma-separated, for `make tf-plan-shared` |
| `TF_VAR_extra_warehouse_principals` | Empty, or an HCL list such as `'["<application id>"]'`: principals outside any domain that need `CAN_USE` on the warehouse |
| `LAKEHOUSE_DOMAIN` | The `domain` of your jobs repo's `platform.yml`; the local context server reads it |

The domain and project are not variables: the Makefile and the plan guard read them from `<JOBS_ROOT>/platform.yml`.

## Build from scratch

For a new workspace and AWS account. A platform admin runs the applies. Every apply target plans and runs the plan guard first. Run the steps in order: each needs values from the one before.

1. **Tools and `.env`.** Install the tools ([Requirements](#requirements)). Clone both repos side by side:
   ```bash
   git clone https://github.com/<owner>/databricks-lakehouse-demo.git && cd databricks-lakehouse-demo
   git clone https://github.com/<owner>/databricks-lakehouse-demo-jobs.git ../databricks-lakehouse-demo-jobs
   cp .env.example .env
   ```
   Fill in `AWS_REGION`, `TF_VAR_platform_name` (keep `lakehouse_platform`), `TF_VAR_github_repository` and `TF_VAR_alert_email`. Then `make setup && make check` (Python environment, pre-commit hooks, lint, import rules, dead-code check and unit tests; a few seconds). The domain and project come from the jobs repo's `platform.yml`.
2. **AWS login.** Create an AWS account and turn on MFA for the root user; don't create root access keys. Enable IAM Identity Center, add a user, create a permission set from the `AdministratorAccess` policy and assign both to the account. Then:
   ```bash
   aws configure sso --profile <profile> --use-device-code
   aws sts get-caller-identity --profile <profile>
   ```
   `--use-device-code` prints a URL and a code instead of opening a browser, which also works over SSH and in WSL. Put the profile name into `.env` as `AWS_PROFILE`. When the session expires: `aws sso login --profile <profile> --use-device-code`.
3. **Databricks login.** Sign up for Free Edition. Put the workspace URL into `.env` as `DATABRICKS_HOST` and log in with OAuth (no token needed). The profile name must match `DATABRICKS_CONFIG_PROFILE`:
   ```bash
   set -a; source .env; set +a
   databricks auth login --host "$DATABRICKS_HOST" --profile <profile>
   databricks current-user me -p <profile>
   databricks warehouses list -p <profile>      # Free Edition has one warehouse
   ```
   Put the warehouse id into `.env` as `DATABRICKS_WAREHOUSE_ID`. If login fails with `state mismatch`, close old login tabs and run it again with `BROWSER=echo`, then open the printed URL in a private window.
4. **State bucket.** `make tf-bootstrap`. Copy the printed bucket name (`lakehouse-platform-tfstate-<account id>`) into `.env` as `TF_STATE_BUCKET` and load `.env` again. Keep `infra/aws/bootstrap/terraform.tfstate`: it is the local, gitignored state of the bucket itself.
5. **Budget.** `make tf-aws`, then confirm the SNS subscription email. In the Billing console, open Cost allocation tags and activate the `Project` tag (it appears after the apply and can take up to 24 hours). The budget counts only resources tagged `Project=lakehouse-platform`, so it stays silent until the tag is active.
6. **Groups.** In the workspace UI make the account groups `<domain>_engineers`, `<domain>_analysts` and `<domain>_viewers`: Settings, Identity and access, Groups, Add group ([GOVERNANCE.md](GOVERNANCE.md), "UI steps"). Unity Catalog accepts only account groups, and on Free Edition only the UI creates them.
7. **Catalogs.** `make catalogs` creates the twelve `<env>_<bronze|silver|gold|ops>` catalogs with SQL (the catalogs API can't on Free Edition).
8. **Domain stack.** `make tf-domain`: the robots, their grants and the secret scopes. It prints the robots' application ids. A domain that declares `app` must run `make tf-domain` again after its first prod deploy, because the app's grants name the prod mart schemas that deploy creates.
9. **Shared stack.** `make tf-shared`: imports the catalogs and the warehouse and sets the warehouse access list. It needs every domain stack applied first. Then `make tf-plan-shared` and `make tf-plan-domain` must both say `No changes.`
10. **Register the domain** in GitHub: the environments, the secrets, the reviewer and the dispatch token ([Register a domain](#register-a-domain)).
11. **Platform release.** Push this repo, then `git tag platform-v<version> origin/main && git push origin platform-v<version>`, so the jobs repo can pin the wheel (the version in `pyproject.toml`).
12. **Source keys.** If a job needs an API key, put it into the three scopes `<domain>_dev`, `_staging` and `_prod` ([Set or rotate a source API key](#set-or-rotate-a-source-api-key)). The jobs repo's README says which keys its jobs read.
13. **Dev house.** An engineer runs the generated `resources/dev_house.sql` once in the SQL editor. It creates the dev schemas and volumes (`CREATE ... IF NOT EXISTS`). Staging and prod schemas come with the first deploy of each.
14. **First deploy.**
    - Dev, from the jobs repo: `databricks bundle deploy -t dev $BUNDLE_VARS`, then `databricks bundle run -t dev $BUNDLE_VARS <project>_pipeline`.
    - Staging: merge a pull request in the jobs repo. Its `deploy` dispatches `domain-deploy.yml`, which deploys and runs the pipeline. It must end `SUCCESS`.
15. **First prod run.** Tag the commit staging passed (`git tag v0.1.0 origin/main && git push origin v0.1.0` in the jobs repo), approve the `<domain>-prod` environment, then start the pipeline (a prod deploy runs nothing): `databricks jobs list --output json | jq '.[] | select(.settings.name | endswith("<project>_pipeline")) | .job_id'` finds the id, then `databricks jobs run-now <job id>`. Check `result_state` is `SUCCESS`.
    - **The first release of a domain needs a bootstrap.** Prod's table triggers are on (`UNPAUSED`), and Databricks refuses to create a job whose trigger names a table that doesn't exist yet (`The table '<env>_silver.<domain>.<table>' does not exist`). Staging doesn't hit it, because its triggers are paused. The first prod deploy therefore creates only the jobs whose triggers it can resolve. Then, in order:
      1. Run the prod jobs that were created (the source jobs first).
      2. Re-run the failed `deploy` job of the same `domain-release` run (`gh run rerun <run id> --failed`) and approve it again. It deploys the same verified commit and creates the next layer of jobs.
      3. Repeat until the deploy succeeds, then start the pipeline.
    - On 2026-12-05 the sample domain needed three deploys: after `m5`, after `open_meteo` and `conformed_dimensions`, and then the rest. Later releases don't need this, because the tables exist.

Check at the end: the persona tests in [GOVERNANCE.md](GOVERNANCE.md), "Check it yourself".

## Run

| Where | How |
|---|---|
| Dev | From the jobs repo: `databricks bundle run -t dev $BUNDLE_VARS <project>_pipeline` (deploy first with `databricks bundle deploy -t dev $BUNDLE_VARS` after a code change) |
| Staging | CI: a push to the jobs repo's `main` runs its `deploy.yml`, which dispatches this repo's `domain-deploy.yml`: it deploys staging and runs the job. Manual: `gh workflow run deploy.yml -R <owner>/databricks-lakehouse-demo-jobs`, or `gh workflow run domain-deploy.yml -R <owner>/databricks-lakehouse-demo -f repo=<owner>/databricks-lakehouse-demo-jobs -f sha=<sha>` |
| Prod | Release by tag in the jobs repo (below): its `release.yml` deploys the bundle to prod without running the job. Start the job from the Jobs page, or from a consumer app if the domain has one |
| A consumer app | Starts the prod job as `sp_<project>_app` (it has `CAN_MANAGE_RUN` on the orchestrator only) |

The bundle deploys to `dev` from a laptop only. `bundle run` of the pipeline starts the orchestrator `<project>_pipeline`, which runs every job in `run_after` order, then `dq_checks`. A green run means every job passed, including each mart's own check steps, and `dq_checks` passed (quality rules, drift, contract).

## Release to prod and roll back

1. Merge the pull request in the jobs repo. Its `deploy.yml` dispatches `domain-deploy.yml` in the platform repo, which deploys staging and runs the job; it is green only when the run ended exactly `SUCCESS`.
2. Check staging if the change needs a look (the staging job's run, the quality tables in `staging_<domain>`).
3. Tag the commit that staging validated and push the tag:
   ```bash
   git fetch origin && git tag v0.3.0 origin/main && git push origin v0.3.0   # in the jobs repo
   ```
   `release.yml` dispatches `domain-release.yml` in the platform repo, which refuses a tag whose commit is not on `main` or has no `SUCCESS` staging run of that commit, then waits for the `<domain>-prod` environment's reviewer and deploys exactly that commit to prod.
4. Start the prod job (the Jobs page, or a consumer app's run button).

To roll back, deploy an older tag: `gh workflow run domain-release.yml -R <owner>/databricks-lakehouse-demo -f repo=<owner>/databricks-lakehouse-demo-jobs -f tag=v0.2.0`, then run the job. Data written by the newer version stays; re-run the affected tasks after the rollback if it changed table contents.

## Infrastructure changes

CI never applies Terraform. The stacks (`aws/bootstrap`, `aws/main`, `databricks/shared`, `databricks/domain`; `databricks/account` is never applied) are applied by a platform admin from a laptop with `make tf-*`, which runs `scripts/plan_guard.py` first. See [infra/AGENTS.md](../infra/AGENTS.md).

## Register a domain

A new domain's jobs repo deploys through this repo. A platform admin runs these once per domain, with `gh` logged in and `.env` loaded (`set -a; source .env; set +a`; never print it). Replace the placeholders: `<domain>` and `<project>` from the jobs repo's `platform.yml`, `<owner>/<platform repo>` (here `VitorHaubold/databricks-lakehouse-demo`) and `<owner>/<jobs repo>` (here `VitorHaubold/databricks-lakehouse-demo-jobs`).

A domain's jobs repo must be public: this repo's `GITHUB_TOKEN` checks it out and compares commits (a private repo would need a read-only deploy key, not built). Deploys of the same repo queue with "latest wins": a pending deploy can be replaced by a newer merge, and only a commit whose staging run passed can be tagged.

1. Apply the domain stack so the robots `sp_<project>_staging` and `sp_<project>_prod` exist (`make tf-domain JOBS_ROOT=../<jobs repo>`).
2. Create the platform repo's two environments, restricted to the platform's `main` (dispatches run the default branch), and make yourself the required reviewer of prod:
   ```bash
   PLATFORM=<owner>/<platform repo>
   ME=$(gh api user --jq .id)
   gh api -X PUT "repos/$PLATFORM/environments/<domain>-staging" --input - <<'JSON'
   {"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
   JSON
   gh api -X PUT "repos/$PLATFORM/environments/<domain>-prod" --input - <<JSON
   {"reviewers": [{"type": "User", "id": $ME}],
    "deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}
   JSON
   for env in <domain>-staging <domain>-prod; do
     gh api -X POST "repos/$PLATFORM/environments/$env/deployment-branch-policies" -f name=main -f type=branch
   done
   ```
3. Set the environments' secrets: the workspace URL and the alert address (values on stdin, never in argv), then each robot's id and a fresh 90-day secret:
   ```bash
   for env in <domain>-staging <domain>-prod; do
     printf %s "$DATABRICKS_HOST" | gh secret set DATABRICKS_HOST --env "$env" --repo "$PLATFORM"
     printf %s "$TF_VAR_alert_email" | gh secret set ALERT_EMAIL --env "$env" --repo "$PLATFORM"
   done
   make sp-secrets TARGETS=github JOBS_ROOT=../<jobs repo> REPO="$PLATFORM"
   ```
   `make sp-secrets` sets `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET` in `<domain>-staging` and `<domain>-prod`. Run it again to rotate.
4. Register the repo: `DOMAIN_REPOS` is one JSON object for all domains, so read it, add the pair and write it back:
   ```bash
   current=$(gh variable get DOMAIN_REPOS --repo "$PLATFORM" 2>/dev/null || echo '{}')
   gh variable set DOMAIN_REPOS --repo "$PLATFORM" \
     --body "$(jq -c '. + {"<owner>/<jobs repo>": "<domain>"}' <<<"$current")"
   ```
5. In the jobs repo, the `dispatch` environment (restricted to branch `main` and tags `v*`; it exists since 2026-12-05) holds the one secret its `deploy.yml` and `release.yml` use. The admin creates a fine-grained token (resource: only the platform repo, permission Actions: read and write) and stores it without pasting it anywhere else:
   ```bash
   gh secret set PLATFORM_DISPATCH_TOKEN --env dispatch --repo <owner>/<jobs repo>
   ```
   (the command asks for the value on the terminal). Without the secret, trigger a deploy by hand:
   ```bash
   gh workflow run domain-deploy.yml -R "$PLATFORM" -f repo=<owner>/<jobs repo> -f sha=<40-character sha on main>
   gh workflow run domain-release.yml -R "$PLATFORM" -f repo=<owner>/<jobs repo> -f tag=v0.1.0
   ```
6. Check it: run `domain-deploy.yml` for the current `main` of the jobs repo; the `checks` job must pass before the `staging` job asks for anything.


## GitHub secrets and variables

Set by [Register a domain](#register-a-domain). In this repo:

| Name | Kind | Scope | Value |
|---|---|---|---|
| `DATABRICKS_HOST`, `ALERT_EMAIL` | Secret | Environments `<domain>-staging` and `<domain>-prod` | Workspace URL; the address that receives job failure emails |
| `DATABRICKS_CLIENT_ID`, `DATABRICKS_CLIENT_SECRET` | Secret | Environments `<domain>-staging` and `<domain>-prod` | Set by `make sp-secrets TARGETS=github`; valid 90 days |
| `DOMAIN_REPOS` | Variable | This repo | JSON object `{"<owner>/<jobs repo>": "<domain>"}` |
| `PLATFORM_DISPATCH_TOKEN` | Secret | Jobs repo, environment `dispatch` | Fine-grained token for this repo only (Actions: read and write) |

The workflows:

| Repo | Trigger | Workflow | What happens |
|---|---|---|---|
| This repo | Pull request and push to `main` | `ci.yml` | Jobs `python` (`make check`), `spark` (local Spark tests), `gitleaks`, `terraform` (fmt and validate, all stacks), `actionlint` |
| This repo | Push of a `platform-v*` tag | `platform-release.yml` | Check the tag equals `platform-v` plus the `pyproject.toml` version, run `make check`, build the wheel and attach it to a GitHub release |
| This repo | Called by the jobs repo | `jobs-ci.yml` | Reusable (`workflow_call`, input `platform_ref`): validate the job folders, check `resources/` is current, check the bundle against the allow-list, run the job tests; no secret |
| This repo | Dispatched by the jobs repo (`repo`, `sha`) | `domain-deploy.yml` | Job `checks` (no environment): sha on `main`, registered domain, validate, generate with no diff, bundle allow-list. Job `staging`: deploy the bundle as the staging robot, run the pipeline for the commit (must end `SUCCESS`), then the context job |
| This repo | Dispatched by the jobs repo (`repo`, `tag`) | `domain-release.yml` | Job `checks`: the tag is on `main`, same static checks. Job `verify`: staging passed for that commit. Job `deploy` (the `<domain>-prod` reviewer approves): deploy the bundle to prod, run nothing |
| Jobs repo | Pull request and push to `main` | `ci` | Calls `jobs-ci.yml` |
| Jobs repo | Push to `main`, or a manual run | `deploy` | Dispatches `domain-deploy.yml` for the commit |
| Jobs repo | Push of a `v*` tag, or a manual run with an older tag (rollback) | `release` | Dispatches `domain-release.yml` for the tag |

## Drift exercise

A person changed access by hand, and Terraform has to deal with it. The case: an admin added the analysts group to the warehouse's access list in the UI (`CAN_USE`), before `warehouse_groups` listed it. The shared stack owns that list, so the change is drift.

1. **See it.** A refresh-only plan compares the state with the workspace and changes nothing. After one `make tf-plan-shared` (it runs `init`), run:
   ```bash
   TF_VAR_warehouse_id="$DATABRICKS_WAREHOUSE_ID" \
   TF_VAR_jobs_roots='["'"$(cd ../databricks-lakehouse-demo-jobs && pwd)"'"]' \
     terraform -chdir=infra/databricks/shared plan -refresh-only -input=false
   ```
   It lists the warehouse permission as changed outside Terraform: the analysts group appears in the access list.
2. **See what apply would do.** `make tf-plan-shared`. The normal plan wants to update the permission and remove the analysts entry, because the list is authoritative. Don't apply yet.
3. **Decide.**
   - The access is wanted: write it in code. Put `analysts: CAN_USE` under `warehouse_groups` in the jobs repo's `platform.yml`, merge, and run `make tf-plan-shared` again. It says `No changes.` Nothing was imported: the resource is the whole list, and the list now matches.
   - The access was a mistake: apply (`make tf-shared`, admin) and let the apply revert it.
4. **When to `import`.** Only for an object Terraform should own that exists outside its state (the catalogs and the starter warehouse in the shared stack are imported this way). For an entry inside an authoritative list there is nothing to import: change the code or let the apply revert it.

### Captured output (first build, 2026-12-05)

Run after the first `make tf-shared`. An admin gave `sample_retail_viewers` `CAN_USE` on the warehouse by hand (the analysts already had it in code, so the viewers stood in for them). Application ids and the warehouse id are replaced by placeholders.

Step 1, `plan -refresh-only` (excerpt; the provider prints the whole list again, so the real change is the one new entry):

```text
Note: Objects have changed outside of Terraform

  # databricks_permissions.warehouse has changed
  ~ resource "databricks_permissions" "warehouse" {
      + access_control {
          + group_name             = "sample_retail_viewers"
          + permission_level       = "CAN_USE"
        }
    }

This is a refresh-only plan, so Terraform will not take any actions to undo
these.
```

Step 2, `make tf-plan-shared`:

```text
  # databricks_permissions.warehouse will be updated in-place
          - group_name             = "sample_retail_viewers" -> null
Plan: 0 to add, 1 to change, 0 to destroy.
plan guard: OK (14 resources checked)
```

The access was not wanted, so `make tf-shared` reverted it (`Apply complete! Resources: 0 added, 1 changed, 0 destroyed.`), and the next `make tf-plan-shared` said `No changes. Your infrastructure matches the configuration.`

## Rotate service principal secrets

Secrets last 90 days. Each run creates a new one and the old ones expire on their own (admin only):

```bash
make sp-secrets TARGETS=env       # the app's secret, into .env
make sp-secrets TARGETS=github    # staging and prod secrets, into the platform repo's environments <domain>-staging and -prod
set -a; source .env; set +a
```

## Set or rotate a source API key

Keys live in the `<domain>_<env>` secret scopes (one per environment), never in `.env`. Put the new value in from a scratch notebook in your user folder (engineers: dev; a workspace admin: staging and prod), then delete the notebook:

```python
# Scratch notebook in your user folder, never in the Git folder. Delete it afterwards:
# its revision history keeps whatever you type here.
from databricks.sdk import WorkspaceClient

WorkspaceClient().secrets.put_secret(
    scope="<domain>_<env>", key="<source_system>_<name>", string_value="<paste the key here>"
)
dbutils.secrets.list("<domain>_<env>")  # shows the key name, never the value
```

A job reads its key by the name in its code, `<source_system>_<name>`. A run that fails with a refused download (HTTP 401 or 403) names the scope and key to check: 401 is a wrong or revoked token, 403 usually an account that has not accepted the source's terms. `put_secret` overwrites an existing key. Jobs read the key at run time, so the next run uses it. Nothing to redeploy.

## `bundle run` keeps waiting after the job ended

`databricks bundle run` can keep waiting after the job has ended. Check the state from another shell with `databricks jobs get-run <run-id> -p "$DATABRICKS_CONFIG_PROFILE"` (the run ID is in the URL that `bundle run` prints), then stop the waiting command once the run shows a final state.


## Cost and teardown

| Resource | Expected monthly cost |
|---|---|
| Databricks Free Edition | US$0 (daily fair-use quota) |
| S3 Terraform state | under US$0.01 |
| AWS Budget, SNS email | US$0 |
| GitHub Actions | US$0 for public repos |

`make teardown CONFIRM=yes` removes one domain and the AWS budget, from the outside in. Without `CONFIRM=yes` it only prints what it would destroy. It needs `.env` loaded. In order, it:

1. destroys the domain stack of `JOBS_ROOT` (its service principals, catalog grants and secret scopes; state `databricks/domains/<domain>.tfstate`);
2. destroys the budget and SNS topic (`infra/aws/main`).

It leaves:
- **The bundles (dev, staging and prod).** They live in the jobs repo: run `databricks bundle destroy` there for each target first, with the variables its deploy passed. The destroy removes the schemas and volumes it deployed.
- **The shared stack** (`infra/databricks/shared`). It keeps `prevent_destroy` on the catalogs and the starter warehouse, because every domain shares them.
- **The state bucket** (`lakehouse-platform-tfstate-<account id>`). It is versioned and has `force_destroy = false`: empty all object versions, then `terraform -chdir=infra/aws/bootstrap destroy`.

A Free Edition workspace costs nothing while idle. Delete the GitHub repository if you no longer need it.

### The v2 teardown (2026-12-06, historical)

The previous version of the platform was removed by name, not with `terraform destroy`: its Terraform state also held the shared Serverless Starter Warehouse, so a destroy would have deleted the warehouse the current platform runs on. Its jobs, catalogs, scopes, principals, groups, GitHub environments and AWS resources went one by one, and the old state went with its bucket. Only the GitHub OIDC provider stayed, because other projects in the AWS account may trust it.

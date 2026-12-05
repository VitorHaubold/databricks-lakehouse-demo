# Runbook

How to run, inspect and fix the pipeline. Load `.env` into the shell first (`set -a; source .env; set +a`). Table names below use `dev`; swap in `staging` or `prod` for `<env>_<domain>` (the catalog; `<domain>` is the `domain` setting). `<project>` is the `project` setting; both are in the jobs repo's `platform.yml`. SQL runs in the workspace SQL editor.

The jobs, the bundle and the staging and prod deploys live in the jobs repo (`databricks-lakehouse-demo-jobs`, cloned next to this repo). Every `databricks bundle` command below runs from it, with these variables set once per shell (`$BUNDLE_VARS` expands to the `--var` options; the platform version is the pin in `platform.yml`):

```bash
cd ../databricks-lakehouse-demo-jobs
BUNDLE_VARS="--var notification_email=$TF_VAR_alert_email --var platform_version=$(sed -n 's/^version: //p' platform.yml)"
```

`make` targets (`replay`, `tf-*`, `teardown`) run from this repo.

## Run

| Where | How |
|---|---|
| Dev | From the jobs repo: `databricks bundle run -t dev $BUNDLE_VARS <project>_pipeline` (deploy first with `databricks bundle deploy -t dev $BUNDLE_VARS` after a code change) |
| Staging | CI: a push to the jobs repo's `main` runs its `deploy.yml`, which dispatches this repo's `domain-deploy.yml`: it deploys staging and runs the job. Manual: `gh workflow run deploy.yml -R <owner>/databricks-lakehouse-demo-jobs`, or `gh workflow run domain-deploy.yml -R <owner>/databricks-lakehouse-demo -f repo=<owner>/databricks-lakehouse-demo-jobs -f sha=<sha>` |
| Prod | Release by tag in the jobs repo (below): its `release.yml` deploys the bundle to prod without running the job. Start the job with the app (below) or from the Jobs page |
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
4. Start the prod job (a consumer app's run button, or the Jobs page).

To roll back, deploy an older tag: `gh workflow run domain-release.yml -R <owner>/databricks-lakehouse-demo -f repo=<owner>/databricks-lakehouse-demo-jobs -f tag=v0.2.0`, then run the job. Data written by the newer version stays; re-run the affected tasks after the rollback if it changed table contents.

## Infrastructure changes are applied by Vitor

CI never applies Terraform: `domain-deploy.yml` and `domain-release.yml` deploy the bundle only. Every stack (`aws/bootstrap`, `aws/main`, `databricks/platform`, `databricks/project`, `databricks/account`) is applied from Vitor's laptop with its `make tf-*` target, which runs `scripts/plan_guard.py` first.

## Register a domain

A new domain's jobs repo deploys through this repo. Vitor runs these once per domain, with `gh` logged in and `.env` loaded (`set -a; source .env; set +a`; never print it). Replace the placeholders: `<domain>` and `<project>` from the jobs repo's `platform.yml`, `<owner>/<platform repo>` (here `VitorHaubold/databricks-lakehouse-demo`) and `<owner>/<jobs repo>` (here `VitorHaubold/databricks-lakehouse-demo-jobs`).

A domain's jobs repo must be public: this repo's `GITHUB_TOKEN` checks it out and compares commits (a private repo would need a read-only deploy key, not built). Deploys of the same repo queue with "latest wins": a pending deploy can be replaced by a newer merge, and only a commit whose staging run passed can be tagged.

1. Apply the domain stack so the robots `sp_<project>_staging` and `sp_<project>_prod` exist (`make tf-domain JOBS_ROOT=../<jobs repo>`).
2. Create the platform repo's two environments, restricted to the platform's `main` (dispatches run the default branch), and make Vitor the required reviewer of prod:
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
5. In the jobs repo, the `dispatch` environment (restricted to branch `main` and tags `v*`; it exists since 2026-12-05) holds the one secret its `deploy.yml` and `release.yml` use. Vitor creates a fine-grained token himself (resource: only the platform repo, permission Actions: read and write) and stores it without pasting it anywhere else:
   ```bash
   gh secret set PLATFORM_DISPATCH_TOKEN --env dispatch --repo <owner>/<jobs repo>
   ```
   (the command asks for the value on the terminal). Without the secret, trigger a deploy by hand:
   ```bash
   gh workflow run domain-deploy.yml -R "$PLATFORM" -f repo=<owner>/<jobs repo> -f sha=<40-character sha on main>
   gh workflow run domain-release.yml -R "$PLATFORM" -f repo=<owner>/<jobs repo> -f tag=v0.1.0
   ```
6. Check it: run `domain-deploy.yml` for the current `main` of the jobs repo; the `checks` job must pass before the `staging` job asks for anything.

## Rotate service principal secrets

Secrets last 90 days. Each run creates a new one and the old ones expire on their own (Vitor only):

```bash
make sp-secrets TARGETS=env       # the app's secret, into .env
make sp-secrets TARGETS=github    # staging and prod secrets, into the platform repo's environments <domain>-staging and -prod
set -a; source .env; set +a
```

## Drop the pre-M10 schemas (once)

The `<project>_<layer>` schemas held the pipeline's tables until M10 Task 10.0 (the example domain only). Task 10.2 removed them from Terraform without deleting them (`infra/databricks/project/legacy.tf`, `destroy = false`). After `make tf-project ENV=<env>` has applied that in an environment (the plan shows them as "forget", nothing as "destroy"), drop them there in the SQL editor (Vitor only; this deletes the legacy tables and landing files and cannot be undone):

```sql
DROP SCHEMA IF EXISTS <env>_<domain>.<project>_gold CASCADE;
DROP SCHEMA IF EXISTS <env>_<domain>.<project>_silver CASCADE;
DROP SCHEMA IF EXISTS <env>_<domain>.<project>_bronze CASCADE;
DROP SCHEMA IF EXISTS <env>_<domain>.<project>_ops CASCADE;
DROP SCHEMA IF EXISTS <env>_<domain>.<project>_landing CASCADE;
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

## CI fails at the AWS step with `Not authorized to perform sts:AssumeRoleWithWebIdentity`

New GitHub repositories sign OIDC tokens with an immutable subject built from IDs. Copy `sub_claim_prefix` from `gh api repos/<owner>/databricks-lakehouse-demo/actions/oidc/customization/sub` into `.env` as `TF_VAR_github_oidc_subject_prefix`, load `.env`, and run `make tf-aws` (README section 6, step 1; `docs/LIMITATIONS_LOG.md`).

## Rename the GitHub repository

The AWS role trusts the repository by name: its OIDC subject is `repo:<owner>@<owner_id>/<name>@<repo_id>`. A rename breaks CI's AWS login until the trust is updated. As admin, in order:

1. Rename on GitHub: `gh repo rename <new-name> -R <owner>/<old-name>`. GitHub keeps the environments, secrets, pull requests and Actions history, and redirects the old URLs.
2. Point the local clone at the new URL: `git remote set-url origin https://github.com/<owner>/<new-name>.git`.
3. In `.env`, set `TF_VAR_github_repository=<owner>/<new-name>` and `TF_VAR_github_oidc_subject_prefix` to the `sub_claim_prefix` that `gh api repos/<owner>/<new-name>/actions/oidc/customization/sub` prints.
4. Load `.env` again, then plan and apply both AWS stacks. Expect in-place updates only: the `Repo` tag everywhere, and the role's trust policy in `aws/main`.
   ```bash
   set -a; source .env; set +a
   make tf-plan-bootstrap && make tf-bootstrap
   make tf-plan-aws && make tf-aws
   ```
5. If `aws/main` created the GitHub OIDC provider (`create_github_oidc_provider = true`), the plan guard refuses its `Repo` tag update: the provider is create-only, because other projects may share it. Review the saved plan, check that it changes tags and the trust policy only, then apply it once without the guard: `terraform -chdir=infra/aws/main apply -input=false plan.out`. The next `make tf-plan-aws` must show `No changes` (done this way on 2026-11-30, DECISIONS #73).
6. Merge any pull request in the jobs repo (or run its `deploy.yml` by hand): the staging deploy proves the new trust works. If the jobs repo is renamed, its `sub_claim_prefix` goes into `TF_VAR_github_extra_oidc_subject_prefixes`.

## Teardown

`make teardown CONFIRM=yes` (Vitor only). It destroys the project stacks of prod, staging and dev, and `infra/aws/main`, and prints the commands for the dev, staging and prod bundles (run them first, from the jobs repo), the platform stack and the state bucket. See the README, "Cost and teardown".

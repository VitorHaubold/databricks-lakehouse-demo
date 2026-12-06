# Runbook

How to build, run, inspect and fix the platform. Load `.env` into the shell first (`set -a; source .env; set +a`; never print it). `<env>` is `dev`, `staging` or `prod`. `<domain>` and `<project>` are the settings in the jobs repo's `platform.yml`; the sample domain is `sample_retail` with the project `sample_stockout`. SQL runs in the workspace SQL editor.

The jobs, the bundle and the staging and prod deploys live in the jobs repo (`databricks-lakehouse-demo-jobs`, cloned next to this repo). Every `databricks bundle` command below runs from it, with these variables set once per shell (`$BUNDLE_VARS` expands to the `--var` options; the platform version is the pin in `platform.yml`):

```bash
cd ../databricks-lakehouse-demo-jobs
BUNDLE_VARS="--var notification_email=$TF_VAR_alert_email --var platform_version=$(sed -n 's/^version: //p' platform.yml)"
```

`make` targets (`tf-*`, `catalogs`, `sp-secrets`, `teardown`) run from this repo.

## Build from scratch

For a new workspace and AWS account, or after "Tear down v2". Vitor runs the applies. Every step plans and runs the plan guard first. The README has the same steps with the tool installs.

1. **Tools and `.env`.** Install the tools, clone both repos side by side, `cp .env.example .env`, fill in `AWS_PROFILE`, `AWS_REGION`, `TF_VAR_platform_name=lakehouse_platform`, `TF_VAR_github_repository`, `TF_VAR_alert_email`, `DATABRICKS_HOST` and `DATABRICKS_CONFIG_PROFILE`. Then `make setup` and `make check`.
2. **Log in.** `aws sso login --profile "$AWS_PROFILE"` and `databricks auth login --host "$DATABRICKS_HOST" --profile "$DATABRICKS_CONFIG_PROFILE"`. Put the warehouse id (`databricks warehouses list`) into `.env` as `DATABRICKS_WAREHOUSE_ID`.
3. **State bucket.** `make tf-bootstrap`. Copy the printed bucket name (`lakehouse-platform-tfstate-<account id>`) into `.env` as `TF_STATE_BUCKET`, and load `.env` again.
   - v2 note, only if `infra/aws/bootstrap/terraform.tfstate` already holds the v2 bucket: move it aside first, so v3 gets its own bucket: `mv infra/aws/bootstrap/terraform.tfstate infra/aws/bootstrap/terraform.tfstate.v2`. Keep the `.v2` file for "Tear down v2".
4. **Budget.** `make tf-aws`, then confirm the SNS subscription email. Activate the `Project` cost allocation tag in the Billing console.
5. **Groups.** In the workspace UI make the account groups `<domain>_engineers`, `<domain>_analysts` and `<domain>_viewers` ([GOVERNANCE.md](GOVERNANCE.md), "UI steps").
6. **Catalogs.** `make catalogs` creates the twelve `<env>_<bronze|silver|gold|ops>` catalogs with SQL (the catalogs API can't on Free Edition).
7. **Domain stack.** `make tf-domain`: the robots, their grants and the secret scopes. It prints the robots' application ids. A domain that declares `app` must re-apply `make tf-domain` after its first prod deploy, because the app's grants name the prod mart schemas that deploy creates.
8. **Shared stack.** `make tf-shared`: imports the catalogs and the warehouse and sets the warehouse access list. It needs every domain stack applied first. If v2 still runs, put the v2 robots' application ids into `TF_VAR_extra_warehouse_principals` (`'["<id>"]'`) so the list keeps them.
9. **Register the domain** in GitHub: the environments, the secrets, the reviewer and the dispatch token ([Register a domain](#register-a-domain)).
10. **Platform release.** Push this repo, then `git tag platform-v<version> origin/main && git push origin platform-v<version>` so the jobs repo can pin the wheel.
11. **Dev house.** An engineer runs the generated `resources/dev_house.sql` once in the SQL editor. It creates the dev schemas and volumes (`CREATE ... IF NOT EXISTS`). Staging and prod schemas come with the first deploy of each.
12. **First deploy.**
    - Dev, from the jobs repo: `databricks bundle deploy -t dev $BUNDLE_VARS`, then `databricks bundle run -t dev $BUNDLE_VARS <project>_pipeline`.
    - Staging: merge a pull request in the jobs repo. Its `deploy` dispatches `domain-deploy.yml`, which deploys and runs the pipeline. It must end `SUCCESS`.
13. **First prod run.** Tag the commit staging passed (`git tag v0.1.0 origin/main && git push origin v0.1.0` in the jobs repo), approve the `<domain>-prod` environment, then start the pipeline (a prod deploy runs nothing): `databricks jobs list --output json | jq '.[] | select(.settings.name | endswith("<project>_pipeline")) | .job_id'` finds the id, then `databricks jobs run-now <job id>`. Check `result_state` is `SUCCESS`.
    - **The first release of a domain needs a bootstrap.** Prod's table triggers are on (`UNPAUSED`), and Databricks refuses to create a job whose trigger names a table that doesn't exist yet (`The table '<env>_silver.<domain>.<table>' does not exist`). Staging doesn't hit it, because its triggers are paused. The first prod deploy therefore creates only the jobs whose triggers it can resolve. Then, in order:
      1. Run the prod jobs that were created (the source jobs first).
      2. Re-run the failed `deploy` job of the same `domain-release` run (`gh run rerun <run id> --failed`) and approve it again. It deploys the same verified commit and creates the next layer of jobs.
      3. Repeat until the deploy succeeds, then start the pipeline.
    - On 2026-12-05 the sample domain needed three deploys: after `m5`, after `open_meteo` and `conformed_dimensions`, and then the rest. Later releases don't need this, because the tables exist.

Check at the end: the persona tests in [GOVERNANCE.md](GOVERNANCE.md), "Check it yourself", and `make tf-plan-domain` and `make tf-plan-shared` both say `No changes.`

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

## Infrastructure changes are applied by Vitor

CI never applies Terraform. The stacks (`aws/bootstrap`, `aws/main`, `databricks/shared`, `databricks/domain`; `databricks/account` is never applied) are applied from Vitor's laptop with `make tf-*`, which runs `scripts/plan_guard.py` first. See `infra/AGENTS.md`.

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
   - The access was a mistake: apply (`make tf-shared`, Vitor) and let the apply revert it.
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

Secrets last 90 days. Each run creates a new one and the old ones expire on their own (Vitor only):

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

## Tear down v2

Vitor only: every step below is destructive or applies infrastructure. Do it after v3 is green (staging `SUCCESS`, a prod tag deployed, persona tests passed). v2 used the catalogs `<env>_supply_chain`, the robots `sp_stockout_radar_*`, the scopes `supply_chain_<env>`, the App `mcp-stockout-context` and AWS resources `stockout-radar-*`.

1. **Old jobs.** From the v2 checkout of the jobs repo (or its last v2 commit), `databricks bundle destroy -t staging` and `-t prod`, with the variables its deploy passed, then `-t dev`. This removes the old jobs, schemas and volumes the bundles deployed.
2. **The App.** `databricks apps delete mcp-stockout-context`. The nightly restart job `stockout_radar_context_app_restart` goes with the bundle or with step 5.
3. **The old catalogs.** In the SQL editor, for each env: `DROP CATALOG IF EXISTS <env>_supply_chain CASCADE;`. Check `SHOW CATALOGS` first: this deletes data.
4. **The old robots and scopes.** Delete the service principals `sp_stockout_radar_staging`, `sp_stockout_radar_prod` and `sp_stockout_radar_app` (Settings, Identity and access, Service principals), and the scopes `supply_chain_dev`, `supply_chain_staging` and `supply_chain_prod`: `databricks secrets delete-scope <scope>`. Then drop their application ids from `TF_VAR_extra_warehouse_principals`, run `make tf-plan-shared` and apply with `make tf-shared`.
5. **The v2 Terraform stacks.** Destroy them from the v2 commit: the `databricks/project` stacks (dev, staging, prod), then `databricks/platform`, with the v2 backend config; then the AWS stack `aws/main` of v2 (the GitHub role and the budget).
6. **The v2 AWS state bucket.** `stockout-radar-tfstate-<account id>`. It is versioned: empty every object version, then destroy the v2 bootstrap, from the v2 commit, with its saved state: `terraform -chdir=infra/aws/bootstrap destroy -state=terraform.tfstate.v2`. Only resources named `stockout-radar-*` belong to v2; the account hosts other projects.
7. **GitHub.** Delete the old environments `staging` and `prod` of the platform repo and of the jobs repo (`gh api -X DELETE repos/<owner>/<repo>/environments/<name>`), and their secrets with them.
8. **`/Workspace/Shared/.bundle`.** The v2 deploys left it. As an admin, delete it in the workspace UI (Workspace, Shared) or with `databricks workspace delete /Workspace/Shared/.bundle --recursive`. Shared stays readable by everyone and writable by admins only ([GOVERNANCE.md](GOVERNANCE.md)).

## Teardown

`make teardown CONFIRM=yes` (Vitor only) destroys one domain's stack (`JOBS_ROOT`) and `infra/aws/main`. Without `CONFIRM=yes` it prints what it would do. Run `databricks bundle destroy` for dev, staging and prod in the jobs repo first. The shared stack and the state bucket stay; see the README, "Cost and teardown".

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
| Staging | CI: a push to the jobs repo's `main` runs its `deploy.yml`, which deploys staging and runs the job. Manual: `gh workflow run deploy.yml -R <owner>/databricks-lakehouse-demo-jobs` |
| Prod | Release by tag in the jobs repo (below): its `release.yml` deploys the bundle to prod without running the job. Start the job with the app (below) or from the Jobs page |
| A consumer app | Starts the prod job as `sp_<project>_app` (it has `CAN_MANAGE_RUN` on the orchestrator only) |

The bundle deploys to `dev` from a laptop only. `bundle run` of the pipeline starts the orchestrator `<project>_pipeline`, which runs every job in `run_after` order, then `dq_checks`. A green run means every job passed, including each mart's own check steps, and `dq_checks` passed (quality rules, drift, contract).

## Release to prod and roll back

1. Merge the pull request in the jobs repo. Its `deploy.yml` deploys staging and runs the job; it is green only when the run ended `SUCCESS`.
2. Check staging if the change needs a look (the staging job's run, the quality tables in `staging_<domain>`).
3. Tag the commit that staging validated and push the tag:
   ```bash
   git fetch origin && git tag v0.3.0 origin/main && git push origin v0.3.0   # in the jobs repo
   ```
   `release.yml` refuses a tag whose commit is not on `main` or has no successful `deploy.yml` run, then deploys exactly that commit to prod. Once the repository is public, the `prod` environment's required reviewer approves it in the Actions run first.
4. Start the prod job (a consumer app's run button, or the Jobs page).

To roll back, deploy an older tag: `gh workflow run release.yml -R <owner>/databricks-lakehouse-demo-jobs -f tag=v0.2.0`, then run the job. Data written by the newer version stays; re-run the affected tasks after the rollback if it changed table contents.

## Infrastructure changes are applied by CI

The project stack (`infra/databricks/project`: schemas, landing volumes, schema grants) is applied by CI. The jobs repo's `deploy.yml` (merge to `main`) applies it to staging and its `release.yml` (`v*` tag, after the `prod` approval) to prod, through this repo's reusable `jobs-deploy.yml` and `jobs-release.yml`, each as that environment's service principal. The steps are plan, `scripts/plan_guard.py`, apply of that exact plan, then the bundle. A refused plan (a delete, a replace, an unknown name) fails the run before anything changes: fix the code, or have Vitor apply it by hand.

Still Vitor's, run from his laptop: the `aws/bootstrap`, `aws/main`, `platform` and `account` stacks, the dev project stack (`make tf-project ENV=dev`), and anything the guard refuses.

**First rollout (done before the jobs moved to their own repo; the same steps apply to the jobs repo's environments), in this order, before merging the pull request that adds this:**
1. `make tf-aws`: the GitHub role loses the `pull_request` trust and gains write access to the project state.
2. `make tf-platform`: the staging and prod service principals gain `CREATE_SCHEMA` and `MANAGE` on their own catalogs. If this fails on `MANAGE`, stop and report the error text.
3. Set the GitHub environments' deployment rules (staging: branch `main`; prod: tag `v*` and branch `main`) and make `AWS_ROLE_ARN`, `AWS_REGION` and `TF_STATE_BUCKET` available to both the `staging` and `prod` environments.
4. Remove the `tf-plan` and `bundle` checks from the `main` ruleset's required status checks (the workflow no longer has them, so the pull request would wait forever).
5. Merge. The first `deploy` run shows the plan and its guard result in the log and summary.

## The context App

Staging only. Its code is deployed by the jobs repo's `deploy.yml`; Terraform owns the App, its grants and the restart job.

```bash
databricks apps get mcp-<project with dashes>-context -o json | jq '{url, state: .app_status.state, compute: .compute_status.state}'
# the App stopped (or the nightly restart failed): restart it with the same task, as yourself
databricks jobs run-now "$(databricks jobs list --name <project>_context_app_restart -o json | jq -r '.[0].job_id')"
# who called what
databricks api post /api/2.0/sql/statements --json '{"warehouse_id":"'"$DATABRICKS_WAREHOUSE_ID"'","statement":"SELECT tool, count(*) AS calls FROM staging_<domain>.ops.context_calls GROUP BY tool"}'
```

If the job is missing, the deploy ran without `platform_version`. If the App is `CRASHED`, read its logs in the Apps page; a deploy of the jobs repo redeploys it.

**After `make tf-platform`.** The platform stack's catalog grants and warehouse permissions are authoritative and don't list the App's service principal, so an apply removes its `USE_CATALOG` and its `CAN_USE` on the warehouse. Re-run the jobs repo's staging deploy afterwards (Actions, `deploy`, Run workflow): the project stack grants `USE_CATALOG` again and the App deploy restores the warehouse resource. Then check that `describe_table` answers through the App.

**Renaming the App (platform 3.0.0).** The App is named `mcp-<project with dashes>-context`, so the first staging apply with 3.0.0 replaces the App that had the old name: a new service principal and a new URL. The plan guard refuses a replace unless it is allowed by address, and only when the change is a rename. Plan staging with:

```bash
make tf-plan-project ENV=staging GUARD_ARGS="--allow-replace 'databricks_app.context[0]' --allow-delete 'databricks_grant.context_app_catalog[0]' --allow-delete 'databricks_permissions.context_app[0]'"
```

The two `--allow-delete` addresses are the grants and permissions of the old App's service principal, which Terraform recreates for the new one in the same apply. After the apply, update the MCP config files of the jobs repo with the new URL (`databricks apps get <new name> -o json | jq -r .url`). Old rows stay in `ops.context_calls`.

## Replay or re-fetch a source's files

A source job that stages files in its landing volume (`landing/<job>/`) can hold some of them back, for example a feed that is released one file at a time, so a run replays history. Release the next file by copying it inside the volume, then run again from the jobs repo. The example domain's helper for its weekly feed is `make replay WEEK=<n> ENV=<env>` (it moves to the jobs repo).

To download again (a changed subset rule, a corrupt file), delete the files to rebuild in the volume, then run the job that owns them; an ingest step that finds every file in place downloads nothing. Bronze already loaded the files it saw: a changed file needs the "Change a table's columns" steps below (a breaking change rebuilds silver from bronze), so check first that bronze really must change.

## Re-run single tasks

```bash
databricks bundle run -t dev $BUNDLE_VARS \
  --only silver,reconcile <job>
databricks bundle run -t dev $BUNDLE_VARS \
  --only <task> --params as_of_date=<YYYY-MM-DD> <job>
```

Run the job that owns the task. `--only` takes task keys from that job's definition: a step of a `jobs/<name>/` folder is the task named after its file without the number (`03_silver_reference.ipynb` is `silver_reference`, `01_dim_date.sql` is `dim_date`); `dq_checks` is a task of the orchestrator `<project>_pipeline` in `resources/<project>_pipeline.job.yml`. A child job run alone records under its own run id. `as_of_date` (`YYYY-MM-DD`) defaults to the latest date the jobs loaded; the orchestrator also has `run_id`, which it passes to its children.

## Debug a failed task

1. Open the run (**Jobs & Pipelines**, the job `<project>_pipeline`; a failed child job is a `run_job_task` there, and its link opens the child run), or from the shell:
   ```bash
   databricks jobs get-run <run-id> -p "$DATABRICKS_CONFIG_PROFILE"                 # each task's state and its own task run id
   databricks jobs get-run-output <task-run-id> -p "$DATABRICKS_CONFIG_PROFILE"     # error and trace of one task
   ```
2. Check what each task recorded (success and failed rows, rows in and out, timings). `<run-id>` is the orchestrator's run id, which it passes to every child job:
   ```sql
   SELECT * FROM dev_<domain>.ops.pipeline_runs
   WHERE run_id = '<run-id>' ORDER BY started_ts;
   ```
3. Fix the cause, deploy (`databricks bundle deploy -t dev $BUNDLE_VARS`, from the jobs repo), and re-run only the failed task and what depends on it.

`dq_checks` runs last, even after an earlier failure (`run_if: ALL_DONE`). Its error lists every problem: `rule failed`, `schema drift` or `contract`. A mart's own check step (for example stale gold or a wrong row count) fails that job instead.

## Quarantine triage

Rows that fail a rule go to `ops.quarantine`, once each, under the first rule they failed. `ops.dq_results` has the per-rule counts.

```sql
SELECT rule_name, source_table, count(*) AS rows_quarantined
FROM dev_<domain>.ops.quarantine
GROUP BY ALL ORDER BY rows_quarantined DESC;

SELECT record_json FROM dev_<domain>.ops.quarantine
WHERE rule_name = '<rule>' LIMIT 20;      -- the row as it arrived

SELECT * FROM dev_<domain>.ops.dq_results
WHERE run_id = '<run-id>' AND NOT passed;
```

Fix the problem at the source (the landing file or the rule's expression in the notebook of the job that owns the table, such as `RULES` in a silver step), then re-run. Quarantine is append-only: old rows stay as evidence.

## Reconciliation mismatch

A job that migrates a legacy extract can compare the legacy table with the rows loaded into silver and write both sides to `ops.reconciliation` before it fails the run.

```sql
SELECT * FROM dev_<domain>.ops.reconciliation
WHERE NOT matches ORDER BY checked_ts DESC;
```

A rows mismatch means rows were lost between bronze and silver: check the task's row counts in `ops.pipeline_runs` and the quarantine rows for that source. A totals mismatch with equal rows means values changed on the way (typing, an unpivot or the dedupe). Compare one business key in both tables.

## Re-run a step that skips when its output is fresh

Some steps skip the write when their output tables have rows and are not older than their inputs, so a change to the step's code alone does not trigger them. Empty the tables the step writes, then re-run the task, and the tasks that read them after it:

```sql
TRUNCATE TABLE dev_<domain>.<schema>.<table>;
```

```bash
databricks bundle run -t dev $BUNDLE_VARS --only <task> <job>
```

## Change a table's columns

The `CREATE TABLE IF NOT EXISTS` statement of a table (or its `ensure_*` spec, or the bronze schema) is the declared schema. A table that already exists is not altered by it, so after a column change the environment differs from the code. `dq_checks` finds that: it fails the run and lists every difference, for example `schema drift conformed.dim_item: column category_id missing`, `... : unexpected column extra` or `... : dept_id is int, declared string`. Fix the environment, never the check.

`DESCRIBE HISTORY <catalog>.<schema>.<table>` shows what changed in a table and when.

**Additive change (a new column).** Update the `CREATE`, and write the column in the same change. Then add it to the existing table, in dev by hand and in staging and prod through Vitor (or let the write do it with `mergeSchema`):

```sql
ALTER TABLE dev_<domain>.<schema>.<table> ADD COLUMN <name> <TYPE> COMMENT '...';
```

The next run's `dq_checks` confirms each environment has the declared columns.

**Breaking change in gold (rename, remove or retype a column).** Gold is derived from silver, so drop the table once and re-run the gold tasks. In dev, do it by hand; in staging and prod, Vitor does it.

```sql
DROP TABLE dev_<domain>.<schema>.<table>;      -- <schema> is a mart, or conformed for a dimension
```

**Breaking change in silver.** Silver holds the merged history, so rebuild it from bronze. Vitor does it outside dev:

1. Drop the table: `DROP TABLE <catalog>.silver.<table>;`.
2. Delete its checkpoint folder, `/Volumes/<catalog>/ops/checkpoints/silver_<table>_from_<bronze table>`, so the stream reads bronze from the start.
3. Re-run the silver task (it creates the table from the new spec) and the tasks after it.

A consumer contract failure (`contract <mart>.<view>: column <name> missing`) means a view or ops table a consumer app reads lost or retyped a column it relies on. Restore the column; if the change is wanted, update the jobs repo's `jobs/<mart>/contract.json` and the consumer's queries.

## Terraform drift demo

1. In the workspace UI, change a grant on a `prod_<domain>` schema (for example revoke `SELECT` from `sp_<project>_app`).
2. `make tf-plan-project ENV=prod` shows the difference and runs the plan guard.
3. `make tf-project ENV=prod` applies the plan and restores the grant (Vitor only).
4. `make tf-plan-project ENV=prod` again says `No changes.`

The jobs repo's `deploy` and `release` plan as the environment's service principal, which sees only its own grants. Their plan can show a grant difference that your plan, as a person, does not.

## Rotate service principal secrets

Secrets last 90 days. Each run creates a new one and the old ones expire on their own (Vitor only):

```bash
make sp-secrets TARGETS=env       # the app's secret, into .env
make sp-secrets TARGETS=github    # staging and prod secrets, as GitHub environment secrets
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

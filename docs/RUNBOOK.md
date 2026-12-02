# Runbook

How to run, inspect and fix the pipeline. Load `.env` into the shell first (`set -a; source .env; set +a`). Table names below use `dev`; swap in `staging` or `prod` for `<env>_supply_chain`. SQL runs in the workspace SQL editor.

The jobs, the bundle and the staging and prod deploys live in the jobs repo (`databricks-lakehouse-demo-jobs`, cloned next to this repo). Every `databricks bundle` command below runs from it, with these variables set once per shell (`$BUNDLE_VARS` expands to the `--var` options; the platform version is the pin in `platform.yml`):

```bash
cd ../databricks-lakehouse-demo-jobs
BUNDLE_VARS="--var notification_email=$TF_VAR_alert_email --var platform_version=$(sed -n 's/^version: //p' platform.yml)"
```

`make` targets (`replay`, `tf-*`, `teardown`) run from this repo.

## Run

| Where | How |
|---|---|
| Dev | From the jobs repo: `databricks bundle run -t dev $BUNDLE_VARS stockout_radar_pipeline` (deploy first with `databricks bundle deploy -t dev $BUNDLE_VARS` after a code change) |
| Staging | CI: a push to the jobs repo's `main` runs its `deploy.yml`, which deploys staging and runs the job. Manual: `gh workflow run deploy.yml -R <owner>/databricks-lakehouse-demo-jobs` |
| Prod | Release by tag in the jobs repo (below): its `release.yml` deploys the bundle to prod without running the job. Start the job with the app (below) or from the Jobs page |
| The app | **Run pipeline** on the status page starts the prod job as `sp_stockout_radar_app` |

The bundle deploys to `dev` from a laptop only. `bundle run` of the pipeline starts the orchestrator `stockout_radar_pipeline`, which runs `m5`, `open_meteo`, `conformed_dimensions` and `stockout_risk` in that order, then `dq_checks`. A green run means every job passed, including the mart's `gold_checks` step (fresh gold, gold row counts), and `dq_checks` passed (quality rules, drift, contract).

## Release to prod and roll back

1. Merge the pull request in the jobs repo. Its `deploy.yml` deploys staging and runs the job; it is green only when the run ended `SUCCESS`.
2. Check staging if the change needs a look (the staging job's run, the quality tables in `staging_supply_chain`).
3. Tag the commit that staging validated and push the tag:
   ```bash
   git fetch origin && git tag v0.3.0 origin/main && git push origin v0.3.0   # in the jobs repo
   ```
   `release.yml` refuses a tag whose commit is not on `main` or has no successful `deploy.yml` run, then deploys exactly that commit to prod. Once the repository is public, the `prod` environment's required reviewer approves it in the Actions run first.
4. Start the prod job (the app's **Run pipeline**, or the Jobs page).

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
databricks apps get mcp-stockout-context -o json | jq '{url, state: .app_status.state, compute: .compute_status.state}'
# the App stopped (or the nightly restart failed): restart it with the same task, as yourself
databricks jobs run-now "$(databricks jobs list --name stockout_radar_context_app_restart -o json | jq -r '.[0].job_id')"
# who called what
databricks api post /api/2.0/sql/statements --json '{"warehouse_id":"'"$DATABRICKS_WAREHOUSE_ID"'","statement":"SELECT tool, count(*) AS calls FROM staging_supply_chain.ops.context_calls GROUP BY tool"}'
```

If the job is missing, the deploy ran without `platform_version`. If the App is `CRASHED`, read its logs in the Apps page; a deploy of the jobs repo redeploys it.

**After `make tf-platform`.** The platform stack's catalog grants and warehouse permissions are authoritative and don't list the App's service principal, so an apply removes its `USE_CATALOG` and its `CAN_USE` on the warehouse. Re-run the jobs repo's staging deploy afterwards (Actions, `deploy`, Run workflow): the project stack grants `USE_CATALOG` again and the App deploy restores the warehouse resource. Then check that `describe_table` answers through the App.

## Replay a week

The pipeline replays history. Release the next weekly sales file, then run again:

```bash
make replay WEEK=1 ENV=dev     # WEEK is 1 to 4
# then, from the jobs repo:
databricks bundle run -t dev $BUNDLE_VARS stockout_radar_pipeline
```

The `ingest` step of the job `m5` (`jobs/m5/01_ingest` in the jobs repo) stages the four weekly files in `landing/m5/_feed/week=N/`, where no stream reads them. `make replay` copies one week inside the volume into `landing/m5/sales_feed/week=N/`, so it needs an environment that has already run once.

## Re-download the M5 files

The `ingest` step downloads nothing when the backfill files and the four `_feed` weeks exist. To fetch again (a changed subset rule, a corrupt file), delete what to rebuild in the volume (`landing/m5/raw/m5-forecasting-accuracy.zip` too, for a fresh download; without it the step rebuilds the files from the zip it already has), then run `m5`. Bronze already loaded the files it saw: a changed backfill needs the "Change a table's columns" steps below (a breaking change rebuilds silver from bronze), so check first that bronze really must change.

## Re-run single tasks

```bash
databricks bundle run -t dev $BUNDLE_VARS \
  --only silver_sales,reconcile m5
databricks bundle run -t dev $BUNDLE_VARS \
  --only fact_stockout_risk --params as_of_date=2016-04-17 stockout_risk
```

Run the job that owns the task: `m5`, `open_meteo`, `conformed_dimensions` or `stockout_risk`. `--only` takes task keys from that job's definition: a step of a `jobs/<name>/` folder is the task named after its file without the number (`03_silver_reference.ipynb` is `silver_reference`, `01_dim_date.sql` is `dim_date`); `dq_checks` is a task of the orchestrator `stockout_radar_pipeline` in `resources/stockout_radar_pipeline.job.yml`. A child job run alone records under its own run id. `as_of_date` (`YYYY-MM-DD`) defaults to the latest loaded sales date; the orchestrator also has `run_id`, which it passes to its children.

## Debug a failed task

1. Open the run (**Jobs & Pipelines**, the job `stockout_radar_pipeline`; a failed child job is a `run_job_task` there, and its link opens the child run), or from the shell:
   ```bash
   databricks jobs get-run <run-id> -p "$DATABRICKS_CONFIG_PROFILE"                 # each task's state and its own task run id
   databricks jobs get-run-output <task-run-id> -p "$DATABRICKS_CONFIG_PROFILE"     # error and trace of one task
   ```
2. Check what each task recorded (success and failed rows, rows in and out, timings). `<run-id>` is the orchestrator's run id, which it passes to every child job:
   ```sql
   SELECT * FROM dev_supply_chain.ops.pipeline_runs
   WHERE run_id = '<run-id>' ORDER BY started_ts;
   ```
3. Fix the cause, deploy (`databricks bundle deploy -t dev $BUNDLE_VARS`, from the jobs repo), and re-run only the failed task and what depends on it.

`dq_checks` runs last, even after an earlier failure (`run_if: ALL_DONE`). Its error lists every problem: `rule failed`, `schema drift` or `contract`. A stale gold snapshot or a wrong risk row count fails the `gold_checks` step of the job `stockout_risk` instead (`stale gold`, `row count`).

## Quarantine triage

Rows that fail a rule go to `ops.quarantine`, once each, under the first rule they failed. `ops.dq_results` has the per-rule counts.

```sql
SELECT rule_name, source_table, count(*) AS rows_quarantined
FROM dev_supply_chain.ops.quarantine
GROUP BY ALL ORDER BY rows_quarantined DESC;

SELECT record_json FROM dev_supply_chain.ops.quarantine
WHERE rule_name = '<rule>' LIMIT 20;      -- the row as it arrived

SELECT * FROM dev_supply_chain.ops.dq_results
WHERE run_id = '<run-id>' AND NOT passed;
```

Fix the problem at the source (the landing file or the rule's expression in the notebook of the job that owns the table, such as `RULES` in `jobs/m5/04_silver_sales.ipynb`), then re-run. Quarantine is append-only: old rows stay as evidence.

## Reconciliation mismatch

The `reconcile` step of the job `m5` (`jobs/m5/05_reconcile`) compares the legacy wide table (bronze) with the rows loaded into silver and writes both sides to `ops.reconciliation` before it fails the run.

```sql
SELECT * FROM dev_supply_chain.ops.reconciliation
WHERE NOT matches ORDER BY checked_ts DESC;
```

| Check | Legacy side | Lakehouse side |
|---|---|---|
| `rows_x_day_columns` | wide rows times day columns | silver backfill rows plus quarantined backfill cells |
| `total_units` | sum of the valid day cells | sum of `units_sold` in silver backfill rows |

A rows mismatch means cells were lost between bronze and silver (check `silver_sales_daily` in `pipeline_runs` (the task name of `04_silver_sales`), and the quarantine rows with `record_source` `legacy_backfill`). A units mismatch with equal rows means values changed on the way (typing, the unpivot or the dedupe). Compare one `item_id` and `store_id` in both tables.

## Re-simulate after a simulation code change

The step `simulate_inventory` of the job `stockout_risk` skips the write when both `sim_` tables have rows and are not older than the latest silver sales. A change to the simulation code alone does not trigger it. Empty the two tables, then re-run the task:

```sql
TRUNCATE TABLE dev_supply_chain.silver.sim_inventory_daily;
TRUNCATE TABLE dev_supply_chain.silver.sim_purchase_orders;
```

```bash
databricks bundle run -t dev $BUNDLE_VARS \
  --only simulate_inventory stockout_risk
```

Re-run the gold tasks that read it afterwards (`fact_inventory_daily`, `fact_stockout_risk` and what follows, all in `stockout_risk`).

## Change a table's columns

The `CREATE TABLE IF NOT EXISTS` statement of a table (or its `ensure_*` spec, or the bronze schema) is the declared schema. A table that already exists is not altered by it, so after a column change the environment differs from the code. `dq_checks` finds that: it fails the run and lists every difference, for example `schema drift conformed.dim_item: column category_id missing`, `... : unexpected column extra` or `... : dept_id is int, declared string`. Fix the environment, never the check.

`DESCRIBE HISTORY <catalog>.<schema>.<table>` shows what changed in a table and when.

**Additive change (a new column).** Update the `CREATE`, and write the column in the same change. Then add it to the existing table, in dev by hand and in staging and prod through Vitor (or let the write do it with `mergeSchema`):

```sql
ALTER TABLE dev_supply_chain.<schema>.<table> ADD COLUMN <name> <TYPE> COMMENT '...';
```

The next run's `dq_checks` confirms each environment has the declared columns.

**Breaking change in gold (rename, remove or retype a column).** Gold is derived from silver, so drop the table once and re-run the gold tasks. In dev, do it by hand; in staging and prod, Vitor does it.

```sql
DROP TABLE dev_supply_chain.<schema>.<table>;      -- <schema> is stockout_risk, or conformed for a dimension
```

**Breaking change in silver.** Silver holds the merged history, so rebuild it from bronze. Vitor does it outside dev:

1. Drop the table: `DROP TABLE <catalog>.silver.<table>;`.
2. Delete its checkpoint folder, `/Volumes/<catalog>/ops/checkpoints/silver_<table>_from_<bronze table>`, so the stream reads bronze from the start.
3. Re-run the silver task (it creates the table from the new spec) and the tasks after it.

A consumer contract failure (`contract stockout_risk.vw_stockout_risk_latest: column p_stockout missing`) means a view or ops table the app reads lost or retyped a column it relies on. Restore the column; if the change is wanted, update the jobs repo's `jobs/stockout_risk/contract.json` and the app's queries (two pull requests, the jobs repo's first).

## Terraform drift demo

1. In the workspace UI, change a grant on a `prod_supply_chain` schema (for example revoke `SELECT` from `sp_stockout_radar_app`).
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

The `stockout_radar_<layer>` schemas held the pipeline's tables until M10 Task 10.0. Task 10.2 removed them from Terraform without deleting them (`infra/databricks/project/legacy.tf`, `destroy = false`). After `make tf-project ENV=<env>` has applied that in an environment (the plan shows them as "forget", nothing as "destroy"), drop them there in the SQL editor (Vitor only; this deletes the legacy tables and landing files and cannot be undone):

```sql
DROP SCHEMA IF EXISTS <env>_supply_chain.stockout_radar_gold CASCADE;
DROP SCHEMA IF EXISTS <env>_supply_chain.stockout_radar_silver CASCADE;
DROP SCHEMA IF EXISTS <env>_supply_chain.stockout_radar_bronze CASCADE;
DROP SCHEMA IF EXISTS <env>_supply_chain.stockout_radar_ops CASCADE;
DROP SCHEMA IF EXISTS <env>_supply_chain.stockout_radar_landing CASCADE;
```

## Set or rotate a source API key

Keys live in the `supply_chain_<env>` secret scopes (one per environment), never in `.env`. Put the new value in from a scratch notebook in your user folder (engineers: dev; a workspace admin: staging and prod), then delete the notebook:

```python
# Scratch notebook in your user folder, never in the Git folder. Delete it afterwards:
# its revision history keeps whatever you type here.
from databricks.sdk import WorkspaceClient

WorkspaceClient().secrets.put_secret(
    scope="supply_chain_<env>", key="kaggle_api_token", string_value="<paste the key here>"
)
dbutils.secrets.list("supply_chain_<env>")  # shows the key name, never the value
```

The M5 download reads `kaggle_api_token` (Kaggle, **Settings**, **API**, **Create new token**). A run that ends with `Kaggle refused the download (HTTP 401)` or `403` names the scope and key to check: 401 is a wrong or revoked token, 403 usually an account that has not accepted the M5 competition rules. `put_secret` overwrites an existing key. Jobs read the key at run time, so the next run uses it. Nothing to redeploy.

## `bundle run` keeps waiting after the job ended

`databricks bundle run` can keep waiting after the job has ended. Check the state from another shell with `databricks jobs get-run <run-id> -p "$DATABRICKS_CONFIG_PROFILE"` (the run ID is in the URL that `bundle run` prints), then stop the waiting command once the run shows a final state.

## CI fails at the AWS step with `Not authorized to perform sts:AssumeRoleWithWebIdentity`

New GitHub repositories sign OIDC tokens with an immutable subject built from IDs. Copy `sub_claim_prefix` from `gh api repos/<owner>/databricks-lakehouse-demo/actions/oidc/customization/sub` into `.env` as `TF_VAR_github_oidc_subject_prefix`, load `.env`, and run `make tf-aws` (README section 8, step 1; `docs/LIMITATIONS_LOG.md`).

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

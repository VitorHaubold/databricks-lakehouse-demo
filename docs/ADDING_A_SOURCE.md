# Adding a data source

How a data engineer takes a new source from "found an API" to "running in prod", in this repo and under its rules. Every step says where it happens, what you produce, and what checks it. Read [GOVERNANCE.md](GOVERNANCE.md) first for who can change what.

> **Status: draft for M10.** The `sources/`, `conformed/`, `datamarts/` layout and the schema drift and consumer contract checks are done. Steps marked **(M10)** describe what M10 still adds: reading the API key in a task. Until then, follow the rest and ask Vitor about those steps.

## The path at a glance

| # | Where | You produce | Checked by |
|---|---|---|---|
| 0 | Notes, dev | A source note: endpoint, auth, limits, volume, incremental key, license | Review of the decision row |
| 1 | PR, then a platform admin applies | Schemas, volumes, grants and a secret scope, as Terraform | `tf-plan` in CI, a person applies |
| 2 | dev | A source folder (code, SQL, job, tests) and, for a new mart, a mart folder; one task per layer and entity | `make check`, `make test-spark` |
| 3 | dev | The whole job running in your own bundle copy | `make deploy ENV=dev`, `make run ENV=dev` |
| 4 | PR | Commits in the right modules; review by a code owner | 7 CI checks, CODEOWNERS |
| 5 | staging, automatic | A full staging run of every task, with QC | `deploy.yml` gate: the run must end `SUCCESS` |
| 6 | prod | A tag on the validated commit, then a checked first run | `release.yml`, prod reviewer, tag ruleset |

Two rules hold throughout:
- **Everything that must exist in staging or prod comes from code.** Creating things by hand is fine for exploring in dev, but anything staging and prod need is Terraform (schemas, volumes, grants, scopes) or job code (tables, views).
- **Staging and prod change only through `main`.** You never deploy or edit them yourself. Merging deploys staging, and a tag deploys prod.

## 0. Research the source (dev)

Write a short source note before any code. It goes into the PR description and a `docs/DECISIONS.md` row:

- **Endpoint and format:** URL, response shape (JSON or CSV), pagination.
- **Auth:** none, API key or OAuth. Where the key comes from and who owns it.
- **Limits:** rate limit, maximum date range per call, outage behavior.
- **Volume:** rows per day now and in a year, and the size of one full backfill.
- **Incremental key:** what tells you what's new (a date, an id, a watermark), and whether old rows get revised.
- **License and terms:** may the data be stored and shown?
- **Grain and keys:** one row per what, and the natural key.

Explore freely in a dev notebook in your Git folder against `dev_supply_chain`. Nothing you create by hand here is part of the deliverable.

## 1. Infrastructure first (PR, then an admin applies)

Anything that holds data or grants access is Terraform, in [infra/databricks/project](../infra/databricks/project), one state per environment:

- **Landing volume** for the raw files: `landing.<source_system>` ([NAMING.md](NAMING.md)). It is derived from your folder: give the job in `sources/<system>/job.yml` a `description:` (it becomes the volume's comment; the plan fails without it). Nothing to edit in `volumes.tf`.
- **Grants**: the project's schemas already grant the environment's service principal what the pipeline needs, so a new table in an existing schema needs no new grant. A new datamart does not need an edit either: `schemas.tf` creates a `gold` schema named like `datamarts/<mart>/` with the `description:` of its job as the comment, and the analysts read it in prod. Only exposing a mart to the app is a deliberate edit (`app_marts` in `grants.tf`). A new schema or volume still needs an admin to run the project apply after the PR merges.
- **API key**: the domain already has one secret scope per environment, `supply_chain_<env>` ([infra/databricks/platform/secrets.tf](../infra/databricks/platform/secrets.tf)), readable by the identity its jobs run as (engineers in dev, the service principal in staging and prod). A new key needs no Terraform and never goes into `.env`. Name it `<source_system>_<name>` (for example `fred_api_key`) and put it into the dev scope yourself from a scratch notebook (engineers have `WRITE` on `supply_chain_dev`; `dbutils.secrets` can only read, so use the Databricks SDK):

```python
# Scratch notebook in your user folder, never in the Git folder. Delete it afterwards:
# its revision history keeps whatever you type here.
from databricks.sdk import WorkspaceClient

WorkspaceClient().secrets.put_secret(
    scope="supply_chain_dev", key="fred_api_key", string_value="<paste the key here>"
)
dbutils.secrets.list("supply_chain_dev")  # shows the key name, never the value
```

  Ask the platform admin to put the staging and prod values in the same way before your job PR merges (step 4); engineers can't write those scopes.

Edit these files like any other, on a branch (in your Git folder or on a laptop, step 3), and open this as its own PR. CI runs `tf-plan` and the plan guard, and a platform admin (Vitor) applies dev, staging and prod with `make tf-project ENV=<env>` after the merge. The job PR in step 4 depends on it, so this one lands first.

## 2. Build the pipeline (dev)

Follow the layers and the module map in [AGENTS.md](../AGENTS.md). A new source goes in its own folder `sources/<system>/` with its code, `sql/` (comments and tags), `job.yml`, tests and `AGENTS.md` (copy `sources/open_meteo/` for an API source). A new datamart goes in `datamarts/<mart>/` the same way, plus `sql/NN_<table>.sql` for its facts and views. Conformed dimensions change only in `conformed/`. Each layer is its own job task, so a failure retries one task, a single task can be re-run, and independent tasks run in parallel.

| Layer | What it holds | Where the code goes | Notes |
|---|---|---|---|
| Landing | Raw files exactly as the API returned them (JSON or CSV), one folder per source and run | `sources/<system>/`: the client (requests, retries, windows, watermark) and the task that writes the files; the task is found through the package's `TASKS` | The task reads the API key from its environment's scope and passes it to the client: `from databricks.sdk.runtime import dbutils`, then `dbutils.secrets.get(scope=f"supply_chain_{ctx.env}", key="<source_system>_<name>")`. Tests pass a fake key. Never put a key in code, a notebook, a job parameter, a log line or Terraform |
| Bronze | Delta tables of what landed, plus `_ingest_ts`, `_source_file`, `_rescued_data`. No transformations | `sources/<system>/`: a `BronzeSource` (explicit schema), run by the engine in `lakehouse/bronze` | Auto Loader, `availableNow`, so each run reads only new files |
| Silver | Typed, deduplicated, validated rows, merged by key | `sources/<system>/`: the transform, merge keys, table specs and rules, run by the engines in `lakehouse/silver` and `lakehouse/quality` | Rows that fail a rule go to `ops.quarantine`, not into silver |
| Gold | Facts and dimensions for consumers; `vw_*` views as the contract | `datamarts/<mart>/sql/NN_<table>.sql`, or a PySpark notebook in `datamarts/<mart>/notebooks/` when SQL isn't enough; a shared dimension goes in `conformed/sql/` | Idempotent: a re-run gives the same table |

Rules that make it pass review:
- **Tables are created by the job's own code** (`CREATE TABLE IF NOT EXISTS` with column comments, or `ensure_*` functions), never by a one-off query, so a fresh environment builds itself on the first run.
- **Changing an existing table's columns:** update the `CREATE` (the declared schema). Add columns through Delta schema evolution on write; for a breaking change, rebuild gold (it's derived) or follow the RUNBOOK for silver. Delta's `DESCRIBE HISTORY` records every change per table, and the drift check in `dq_checks` fails a run whose environment doesn't match the code.
- **Declare every table you create.** The drift check compares each environment with the code, so the table must be reachable from a package's `DECLARED`: a `CREATE TABLE IF NOT EXISTS` in your `sql/` folder (or notebook) is read automatically for every source, mart and `conformed/sql`; silver specs (`TABLES`), bronze sources (`SOURCES`) and the DDL of an ops table go into your package's `declared.py` (exported as `DECLARED`), which `lakehouse.tasks` discovers. A table you forget is never checked.
- **Names** follow [NAMING.md](NAMING.md). Simulated data is labeled. Every new table is tagged in the `99_tags.sql` of its owner (`tests/sql/test_tag_coverage.py` fails otherwise).
- **Catalogs are never hard-coded**: `config.Names` in Python, `:catalog` in SQL, a `catalog` widget in notebooks.
- **Sources that revise recent values** (FRED revises recent weeks): each run re-fetches a lookback before the watermark (FRED: 8 weeks), bronze keeps every landed file, and silver MERGEs by key, so a revision overwrites the old value. Record the lookback in the source note.
- **Heavy payloads**: read incrementally (Auto Loader, watermarks), merge by key, cluster big tables (`CLUSTER BY`). Never `collect()` or `toPandas()` on unbounded data.
- **Tests**: unit tests in the module (`make check`), a local Spark test on tiny hand-made rows in `tests/spark/` (`make test-spark`). Mock only what is outside the repo (HTTP, the clock, `dbutils`).

### Files a new source or datamart touches

Your own folder holds most of the work. These shared files also change, in the same PR unless noted:

| File | For a new source | For a new datamart |
|---|---|---|
| `sources/<system>/` or `datamarts/<mart>/` | the package: `__init__.py` exporting `TASKS` and `DECLARED`, code, `sql/98_comments.sql` and `sql/99_tags.sql`, `job.yml`, `tests/`, `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`) | the same, plus `sql/NN_<table>.sql`; `CONTRACT` too if an app reads it |
| `lakehouse/tasks/cli.py` | nothing: `lakehouse.tasks` discovers your package | nothing |
| `resources/stockout_radar_pipeline.job.yml` | regenerate it with `make orchestrator`, or paste the YAML the stale-file test prints (sources run first, by folder name) | the same (marts run after the sources and `conformed_dimensions`, by folder name) |
| `lakehouse/config/constants.py` | nothing | nothing: any lowercase schema name is accepted |
| `pyproject.toml` | nothing: the "sources are independent" contract covers `sources.*` | nothing |
| `tests/pipeline_parts.py`, `tests/test_landing_volumes.py` | nothing: they merge every discovered package | nothing |
| `.github/CODEOWNERS` | a `/sources/<system>/` line | a `/datamarts/<mart>/` line |
| `infra/databricks/project`, `scripts/plan_guard.py` | nothing: the volume or schema, its comment (the job's `description:`), the analysts' read grant and the guard's names come from your folder; an admin applies the project stack after the merge | nothing (same); the app sees a mart only after a line in `app_marts` (`grants.tf`) |
| `docs/DECISIONS.md` | the source note row | a row for the mart |

## 3. Run the whole job in dev

Two ways to deploy and run your own dev copy. Both deploy as you, to the `dev` target only.

**From the workspace UI (a Git folder).** One-time setup: link your GitHub account (**Settings**, **Linked accounts**); the repository needs the Databricks GitHub app installed (a repository admin does that once); then **New**, **Git folder** in your user folder, with the repository URL. Then:
1. In the Git dialog (**Git** next to the folder name), **Create Branch** from `main`, for example `m10-fred`.
2. Edit the files in the workspace editor, or in a notebook while exploring.
3. Open `databricks.yml`, click the deployments icon, choose the target **dev**, and click **Deploy**; confirm the dialog. The **Bundle resources** pane lists your jobs; the play icon next to one runs it.
4. Never choose `staging` or `prod` there: a UI deploy runs as you, while those targets must change only through `main` (step 5) and a tag (step 6).
5. **First time only, check that the workspace can build the wheel**: the bundle builds it with `uv build`. If **Deploy** fails at that step, deploy from a laptop instead (below) and note it in the walkthrough log.

**From a laptop:**

```bash
set -a; source .env; set +a
make deploy ENV=dev          # your own copy: [dev <you>] stockout_radar_pipeline and its four child jobs
make run ENV=dev             # the orchestrator: every job, including everyone else's
```

Add the tasks of a new source or mart to the `job.yml` in its own folder (with their `depends_on`). The orchestrator [resources/stockout_radar_pipeline.job.yml](../resources/stockout_radar_pipeline.job.yml) is generated from those folders: run `make orchestrator`, or, if `make check` (or CI) fails with the stale-file test, paste the YAML it prints over the file. The schedule lives on the orchestrator: it is code, paused outside prod. Re-run single tasks of one job while iterating (the job key is the name of the `job.yml`'s job):

```bash
databricks bundle run -t dev --var notification_email="$TF_VAR_alert_email" --only <task>[,<task>] <job>      # for example --only silver_sales_daily,reconcile source_m5
```

You're done with dev when a full run ends `SUCCESS`, `dq_checks` passes, a second run changes nothing it shouldn't, and the numbers match the source note.

## 4. Pull request

In a Git folder, commit and push from the Git dialog (**Commit & Push**), then open the pull request on GitHub. Commit on a short-lived branch with Conventional Commits, one logical change per commit (`feat(ingest): …`, `feat(bronze): …`, `feat(sql): …`). In the PR description, include:
- the source note from step 0,
- the dev run ID and what it measured (rows per layer, duration),
- anything you deliberately left out.

CI must pass all 7 checks. Then a **code owner** of the area reviews it ([CODEOWNERS](../.github/CODEOWNERS)): someone who knows that source or mart, never the author, and not just "an admin". A new source or mart adds its own line to `.github/CODEOWNERS` in the same PR (`tests/test_codeowners.py` fails otherwise). Merge with rebase.

## 5. Staging validates it (automatic)

The merge runs `deploy.yml`: it deploys staging as `sp_stockout_radar_staging` and runs the **whole** job. The workflow is green only if the run ends `SUCCESS`, which covers your tasks, every other task, quality rules, gold row counts and reconciliation.

Then check what consumers see before you ask for a release:
- The `vw_*` views kept their columns: the app and analysts read only those.
- `ops.dq_results`, `ops.quarantine` and `ops.reconciliation` in `staging_supply_chain` look as expected.
- The consumer contract check in `dq_checks` asserts the columns and types of the views and ops tables the app reads, listed in `datamarts/<mart>/contract.json`. If the app starts reading a new column or object, add it there in the same pull request: `frontend/src/lib/server/contract.test.ts` fails when a query uses a column the contract doesn't list.

If staging fails, fix it with a new PR. Staging is never edited by hand.

## 6. Release to prod (release admin)

When staging is green and checked, the release admin tags that exact commit:

```bash
git fetch origin && git tag v0.4.0 <commit> && git push origin v0.4.0
```

`release.yml` refuses a commit that isn't on `main` or didn't pass staging. It then waits for the prod reviewer (once the repository is public) and deploys that commit as `sp_stockout_radar_prod`. Deploying doesn't run the job, so finish the release:

1. Start a prod run (the app's **Run pipeline**, or the Jobs page) and confirm it ends `SUCCESS`.
2. Check the app's quality page: rules pass, quarantine as expected, reconciliation matches.
3. If anything is wrong, roll back with `gh workflow run release.yml -f tag=<previous tag>` and re-run the affected tasks.

## Checklist for the PR description

```
- [ ] Source note (endpoint, auth, limits, volume, incremental key, license, grain)
- [ ] Infra PR merged and applied in dev, staging and prod (volume, grants, secret scope)
- [ ] No secret in code, notebooks, job parameters or Terraform
- [ ] One task per layer and entity; tables created by the job's own code
- [ ] Names per NAMING.md; new tables tagged; simulated data labeled
- [ ] A `.github/CODEOWNERS` line for the new source or mart folder
- [ ] Unit and local Spark tests; make check green
- [ ] Full dev run SUCCESS (run ID: …), re-run idempotent
- [ ] DECISIONS row; docs changed with the behavior
```

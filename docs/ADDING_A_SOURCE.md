# Adding a data source

How a data engineer takes a new source from "found an API" to "running in prod", in this repo and under its rules. You can do all of it in the Databricks workspace UI and on GitHub; a laptop is optional. Every step says where it happens, what you produce, and what checks it. Read [GOVERNANCE.md](GOVERNANCE.md) first for who can change what.

## The path at a glance

| # | Where | You produce | Checked by |
|---|---|---|---|
| 0 | Notes | A source note: endpoint, auth, limits, volume, incremental key, license | Review of the decision row |
| 1 | Workspace UI | A Git folder and a branch from `main` | You can edit files on the branch |
| 2 | Scratch notebook | The API key in `supply_chain_dev` (if the source has one) | `dbutils.secrets.list` shows its name |
| 3 | Workspace UI | Your folder `sources/<system>/` (or `datamarts/<mart>/`): code, SQL, job, tests | CI: `python` and `spark` jobs |
| 4 | Workspace UI | The shared files: a CODEOWNERS line and the regenerated orchestrator | The two tests that print the fix |
| 5 | Workspace UI | A deployed copy of the bundle in dev and a full run | A run that ends `SUCCESS`, `dq_checks` passes |
| 6 | Platform admin | The new volume or schema, applied from your branch | `tf-plan` in CI, then the dev run finds it |
| 7 | Git dialog, GitHub | A pull request, reviewed by a code owner | The 7 CI jobs, CODEOWNERS |
| 8 | Staging, automatic | A full staging run of every task, with QC | `deploy.yml`: the run must end `SUCCESS` |
| 9 | Release admin | A tag on the validated commit, then a checked first run | `release.yml`, prod reviewer, tag ruleset |

Two rules hold throughout:
- **Everything that must exist in staging or prod comes from code.** Creating things by hand is fine for exploring in dev. Anything staging and prod need is job code (tables, views) or Terraform, and the Terraform (schemas, volumes, grants) is derived from your folder, so you write none of it.
- **Staging and prod change only through `main`.** You never deploy or edit them yourself. Merging deploys staging, and a tag deploys prod.

## 0. Research the source (notes)

Write a short source note before any code. It goes into the PR description and a `docs/DECISIONS.md` row:

- **Endpoint and format:** URL, response shape (JSON or CSV), pagination.
- **Auth:** none, API key or OAuth. Where the key comes from and who owns it. Whether terms must be accepted first: Kaggle answers 403 until the account accepts the competition rules.
- **Limits:** rate limit, maximum date range per call, outage behavior.
- **Volume:** rows per day now and in a year, and the size of one full backfill. Also the folder layout you plan in the landing volume: what lands where (`raw/` for downloads kept as received, staged folders for files released later), as [sources/m5/AGENTS.md](../sources/m5/AGENTS.md) describes for M5.
- **Incremental key:** what tells you what's new (a date, an id, a watermark), and whether old rows get revised.
- **License and terms:** may the data be stored and shown?
- **Grain and keys:** one row per what, and the natural key.

Explore freely in a notebook in your Git folder against `dev_supply_chain`. Nothing you create by hand here is part of the deliverable.

## 1. Git folder and branch (workspace UI)

One-time setup:
1. Link your GitHub account: **Settings**, **Linked accounts**.
2. The repository needs the Databricks GitHub app installed. A repository admin does that once.
3. **New**, **Git folder**, in your user folder, with the repository URL.

Then, in the Git dialog (**Git** next to the folder name), **Create Branch** from `main`, for example `m10-fred`. Everything below happens on this branch.

## 2. The source key, if the source has one (scratch notebook)

Name the key `<source_system>_<name>` (for example `fred_api_key`). It never goes into `.env`, code, a committed notebook, a job parameter or Terraform. The domain already has one secret scope per environment, `supply_chain_<env>` ([infra/databricks/platform/secrets.tf](../infra/databricks/platform/secrets.tf)). Engineers have `WRITE` on `supply_chain_dev`. `dbutils.secrets` can only read, so use the Databricks SDK in a scratch notebook:

```python
# Scratch notebook in your user folder, never in the Git folder. Delete it afterwards:
# its revision history keeps whatever you type here.
from databricks.sdk import WorkspaceClient

WorkspaceClient().secrets.put_secret(
    scope="supply_chain_dev", key="fred_api_key", string_value="<paste the key here>"
)
dbutils.secrets.list("supply_chain_dev")  # shows the key name, never the value
```

This snippet is a template. Replace the key name and the value placeholder before you run it. Run unchanged, it stores the literal text `<paste the key here>` as the key.

Staging and prod values are put in the same way by the platform admin, before your PR merges: engineers can't write those scopes. The scopes exist only after `make tf-platform` has run (README, section 5, step 9, covers the order on a fresh clone).

## 3. Your folder (workspace UI)

Everything goes in `sources/<system>/` or, for a mart, `datamarts/<mart>/`. Copy `sources/open_meteo/` for an API source. Before you edit code, read [AGENTS.md](../AGENTS.md) and the `AGENTS.md` of the module you copy.

| In the folder | What it holds |
|---|---|
| `__init__.py` | Required, so the folder is a package. It can be empty for a source built only from notebooks and SQL. A Python source exports `TASKS` (task name to function), and optionally `DECLARED` (tables it creates), `CONTRACT` (columns an app reads) and `CHECK_TASKS`. `lakehouse.tasks` discovers every folder and merges these; nothing else registers them. A duplicate task or table name fails and names both folders |
| `job.yml` | One Databricks job. The key is `source_<system>` or `mart_<mart>` ([NAMING.md](NAMING.md)). A `description:` is required: it becomes the comment of the landing volume or the mart schema. Then the tasks with their `depends_on`, and the `as_of_date` and `run_id` parameters, copied from an existing `job.yml` |
| `sql/` | `NN_<table>.sql` run in order, each with `CREATE TABLE IF NOT EXISTS` (the drift check reads it automatically), then `98_comments.sql` and `99_tags.sql` |
| `notebooks/` | PySpark notebooks for what SQL can't do, or a whole source without Python. Each reads the catalog from a `catalog` widget. A notebook that creates a table names it in a `target = f"{catalog}.<schema>.<table>"` line and creates it with `CREATE TABLE IF NOT EXISTS {target}`, so the drift check reads it; a landing notebook that only writes files needs neither. Each has a local test in `tests/spark/test_<your folder>.py`, run with `run_notebook` from `tests/notebooks.py` (a stub `dbutils` with widgets and secrets) |
| `tests/`, `AGENTS.md`, `CLAUDE.md` | Tests, the module's rules, and a `CLAUDE.md` that holds only `@AGENTS.md` |

Each layer is its own job task, so a failure retries one task, a task can be re-run alone, and independent tasks run in parallel.

| Layer | What it holds | Where the code goes | Notes |
|---|---|---|---|
| Landing | Raw files exactly as the API returned them, one folder per source and run | `sources/<system>/`: the client (requests, retries, windows, watermark) and the task that writes the files | The task reads the key and passes it to the client (see the rules below) |
| Bronze | Delta tables of what landed, plus `_ingest_ts`, `_source_file`, `_rescued_data`. No transformations | A `BronzeSource` (explicit schema), run by the engine in `lakehouse/bronze` | Auto Loader, `availableNow`: each run reads only new files |
| Silver | Typed, deduplicated, validated rows, merged by key | The transform, merge keys, table specs and rules, run by `lakehouse/silver` and `lakehouse/quality` | Rows that fail a rule go to `ops.quarantine`, not into silver |
| Gold | Facts and dimensions for consumers; `vw_*` views as the contract | `datamarts/<mart>/sql/` or `notebooks/`; a shared dimension goes in `conformed/sql/` | Idempotent: a re-run gives the same table |

Rules that make it pass review:
- **Tables are created by the job's own code** (`CREATE TABLE IF NOT EXISTS` with column comments, or `ensure_*` functions), never by a one-off query, so a fresh environment builds itself on the first run.
- **Declare every table you create.** The drift check in `dq_checks` compares each environment with the code. A `CREATE` in your `sql/` or `notebooks/` is read automatically. Silver specs, bronze sources and ops DDL go in a `declared.py` exported as `DECLARED`. A table you forget is never checked.
- **Changing an existing table's columns:** update the `CREATE`. Add columns through Delta schema evolution on write. For a breaking change, rebuild gold (it's derived) or follow the RUNBOOK for silver.
- **The key is read inside the task**, with `from databricks.sdk.runtime import dbutils  # noqa: PLC0415` imported inside the function, as in `lakehouse/runtime/runs.py`, because `dbutils` exists only on Databricks. Then `dbutils.secrets.get(scope=f"supply_chain_{ctx.env}", key="<source_system>_<name>")`. Nothing else in the module reads `dbutils` ([DECISIONS #67](DECISIONS.md)).
- **Inject the HTTP call and the key getter**, so a test passes fakes: `ingest_m5(ctx, get=requests.get, token=_kaggle_token)` in [sources/m5/ingest.py](../sources/m5/ingest.py).
- **Names** follow [NAMING.md](NAMING.md). Simulated data is labeled. Every new table is tagged in your `99_tags.sql` (`tests/sql/test_tag_coverage.py` fails otherwise). Catalogs are never hard-coded: `config.Names` in Python, `:catalog` in SQL, a `catalog` widget in notebooks.
- **Sources that revise recent values** (FRED revises recent weeks): each run re-fetches a lookback before the watermark (FRED: 8 weeks), bronze keeps every landed file, and silver MERGEs by key, so a revision overwrites the old value. Record the lookback in the source note.
- **Heavy payloads**: read incrementally (Auto Loader, watermarks), merge by key, cluster big tables (`CLUSTER BY`). Never `collect()` or `toPandas()` on unbounded data.
- **Tests**: unit tests in the module. A task that runs inside `tracked` needs Spark, so its test goes in `tests/spark/` (see `test_ingest_m5_task.py`). A fixture shared by several test folders goes in `tests/` (on the pytest `pythonpath`), as `tests/m5_mini.py` does. Mock only what is outside the repo (HTTP, the clock, `dbutils`). In the UI you can't run pytest: CI runs it on your PR, and you can push early to see it.

## 4. Shared files

Almost nothing outside your folder changes. Two files do:

| File | What to do |
|---|---|
| `.github/CODEOWNERS` | Add one line, `/sources/<system>/  @<owner>` (or `/datamarts/<mart>/`). `tests/test_codeowners.py` fails without it and prints the exact line to add |
| `resources/stockout_radar_pipeline.job.yml` | The orchestrator. It is generated from the `job.yml` files (sources by folder name, then conformed, then marts), so never edit it by hand |

On a laptop, regenerate the orchestrator with `make orchestrator`. In the UI only, `scripts/tests/test_orchestrator.py` fails in the CI `python` job and prints the whole file: paste it over the file in the workspace editor. You don't need a terminal.

Changing an existing source usually touches your folder only. You regenerate the orchestrator only when you add or remove a `job.yml`, and add a CODEOWNERS line only for a new folder. A new mart is exposed to the app only by adding its name to `app_marts` in [infra/databricks/project/grants.tf](../infra/databricks/project/grants.tf), a deliberate edit. Analysts read every mart in prod without one. Add a row to `docs/DECISIONS.md` for the source note.

## 5. Deploy and run in dev (workspace UI)

Deploy and run your own copy, as you, to the `dev` target only:
1. Open `databricks.yml`, click the deployments icon, choose the target **dev**, and click **Deploy**; confirm the dialog.
2. The **Bundle resources** pane lists your jobs. The play icon next to one runs it. You can run only your own child job (`source_<system>`) before the orchestrator is regenerated; the full pipeline needs the regenerated file.
3. Never choose `staging` or `prod` there: a UI deploy runs as you, while those targets must change only through `main` (step 8) and a tag (step 9).
4. **First time only, check that the workspace can build the wheel**: the bundle builds it with `uv build`. If **Deploy** fails at that step, deploy from a laptop instead (below) and note it in the PR.

The run needs the landing volume or the mart schema, which step 6 creates. Do step 6 first for a new source or mart.

**From a laptop**, load `.env` first:

```bash
set -a; source .env; set +a
make deploy ENV=dev          # your own copy: [dev <you>] stockout_radar_pipeline and its child jobs
make run ENV=dev             # the orchestrator: every job, including everyone else's
```

The `.env` load is also what sets `$TF_VAR_alert_email`, which re-running single tasks needs. The job key is the name in the `job.yml`:

```bash
databricks bundle run -t dev --var notification_email="$TF_VAR_alert_email" --only <task>[,<task>] <job>      # for example --only silver_sales_daily,reconcile source_m5
```

You're done with dev when a full run ends `SUCCESS`, `dq_checks` passes, a second run changes nothing it shouldn't, and the numbers match the source note.

## 6. New storage: the platform admin applies

A new source adds a landing volume `landing.<source_system>`. A new mart adds a schema named like the mart, with its grants. Both are derived from your folder (`volumes.tf`, `schemas.tf`, `grants.tf` read the `job.yml` files), so you edit no Terraform. The CI `tf-plan` job shows them on your PR. It plans the staging state, so its summary shows a `Plan: N to add` line when your folder adds a volume or schema, and the plan guard must pass.

Today the platform admin applies the project stack from your branch, before you can run in dev:
1. Push the branch early (**Commit & Push** in the Git dialog) and ask the admin to apply it.
2. The admin runs `make tf-project ENV=dev`, so you can run in dev.
3. Before you merge, the admin runs it for `staging` and `prod` too. The staging run that the merge starts then finds the volume or schema.

A source whose plan shows "No changes" (a new table in an existing schema, a change to an existing source) needs none of this. This is how it works today, and the steps may change: the rule that stays is that storage comes from Terraform, never from a hand-made object.

## 7. Pull request (Commit & Push, then GitHub)

In the Git dialog, **Commit & Push**, then open the pull request on GitHub. Commit on a short-lived branch with Conventional Commits, one logical change per commit (`feat(m5): …`, `feat(sql): …`). In the PR description, include:
- the source note from step 0,
- the dev run ID and what it measured (rows per layer, duration),
- anything you deliberately left out.

CI must pass all 7 jobs of `.github/workflows/ci.yml`: `python` (`make check`: lint, import boundaries, dead code, unit tests, the CODEOWNERS and orchestrator tests), `spark` (`make test-spark`), `terraform` (`make tf-check`), `gitleaks`, `tf-plan` (staging plan and plan guard), `bundle` (`databricks bundle validate -t staging`) and `frontend`. Then a **code owner** of the area reviews it ([CODEOWNERS](../.github/CODEOWNERS)): someone who knows that source or mart, never the author, and not just "an admin". Merge with rebase.

## 8. Staging validates it (automatic)

The merge runs `deploy.yml`: it deploys staging as `sp_stockout_radar_staging` and runs the **whole** job. The workflow is green only if the run ends `SUCCESS`, which covers your tasks, every other task, quality rules, gold row counts and reconciliation.

Then check what consumers see before you ask for a release:
- The `vw_*` views kept their columns: the app and analysts read only those.
- `ops.dq_results`, `ops.quarantine` and `ops.reconciliation` in `staging_supply_chain` look as expected.
- The consumer contract check in `dq_checks` asserts the columns and types of the views and ops tables the app reads, listed in `datamarts/<mart>/contract.json`. If the app starts reading a new column or object, add it there in the same pull request: `frontend/src/lib/server/contract.test.ts` fails when a query uses a column the contract doesn't list.

If staging fails, fix it with a new PR. Staging is never edited by hand.

## 9. Release to prod (release admin)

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
- [ ] Source note (endpoint, auth, terms, limits, volume and folder layout, incremental key, license, grain)
- [ ] Key in the dev scope; admin put the staging and prod values in (if the source has a key)
- [ ] Admin applied the project stack from the branch (dev, then staging and prod) if the plan adds a volume or schema
- [ ] No secret in code, notebooks, job parameters or Terraform
- [ ] One task per layer and entity; tables created by the job's own code
- [ ] Names per NAMING.md; new tables tagged; simulated data labeled
- [ ] A `.github/CODEOWNERS` line and a regenerated orchestrator for a new source or mart folder
- [ ] Unit and local Spark tests; the CI `python` and `spark` jobs green
- [ ] Full dev run SUCCESS (run ID: …), re-run idempotent
- [ ] DECISIONS row; docs changed with the behavior
```

# Adding a data source

How a data engineer takes a new source from "found an API" to "running in prod", in this repo and under its rules. Every step says where it happens, what you produce, and what checks it. Read [GOVERNANCE.md](GOVERNANCE.md) first for who can change what.

> **Status: draft for M10.** Steps marked **(M10)** describe what M10 adds: the `sources/`, `conformed/`, `datamarts/` layout, the `supply_chain_<env>` secret scopes, CODEOWNERS and the schema drift and consumer contract check. Until then, follow the rest and ask Vitor about those steps.

## The path at a glance

| # | Where | You produce | Checked by |
|---|---|---|---|
| 0 | Notes, dev | A source note: endpoint, auth, limits, volume, incremental key, license | Review of the decision row |
| 1 | PR, then a platform admin applies | Schemas, volumes, grants and a secret scope, as Terraform | `tf-plan` in CI, a person applies |
| 2 | dev | Landing, bronze, silver and gold code, one task per layer and entity, with tests | `make check`, `make test-spark` |
| 3 | dev | The whole job running in your own bundle copy | `make deploy ENV=dev`, `make run ENV=dev` |
| 4 | PR | Commits in the right modules; review by a code owner | 7 CI checks, CODEOWNERS (M10) |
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

- **Landing volume** for the raw files: `stockout_radar_landing.<source_system>` ([NAMING.md](NAMING.md)). Add it to `volumes.tf`.
- **Grants**: the project's schemas already grant the environment's service principal what the pipeline needs, so a new table in an existing schema needs no new grant. A new consumer (for example analysts reading a new gold table) does: add it to `grants.tf`.
- **Secret scope (M10)**: `supply_chain_<env>`, one per environment, read by that environment's service principal. Terraform creates the scope and its access list, never the secret value. The value goes in through a script that reads it from `.env` ([scripts/sp_secrets.py](../scripts/sp_secrets.py) is the existing pattern).

Open this as its own PR. CI runs `tf-plan` and the plan guard, and a platform admin (Vitor) applies dev, staging and prod with `make tf-project ENV=<env>` after the merge. The job PR in step 4 depends on it, so this one lands first.

## 2. Build the pipeline (dev)

Follow the layers and the module map in [AGENTS.md](../AGENTS.md). Each layer is its own job task, so a failure retries one task, a single task can be re-run, and independent tasks run in parallel.

| Layer | What it holds | Where the code goes | Notes |
|---|---|---|---|
| Landing | Raw files exactly as the API returned them (JSON or CSV), one folder per source and run | `ingest` module: the client (requests, retries, windows, watermark); `tasks`: the entry point that writes the files | Read the API key with `dbutils.secrets.get(scope, key)` in `tasks` only (M10). Never put a key in code, a notebook, a job parameter or Terraform |
| Bronze | Delta tables of what landed, plus `_ingest_ts`, `_source_file`, `_rescued_data`. No transformations | `bronze` module: add a `BronzeSource` (explicit schema) to `SOURCES` | Auto Loader, `availableNow`, so each run reads only new files |
| Silver | Typed, deduplicated, validated rows, merged by key | `silver` module (transform + keys), `quality` module (rules) | Rows that fail a rule go to `ops.quarantine`, not into silver |
| Gold | Facts and dimensions for consumers; `vw_*` views as the contract | `sql/gold/NN_<table>.sql`, or a PySpark notebook in `notebooks/` when SQL isn't enough | Idempotent: a re-run gives the same table |

Rules that make it pass review:
- **Tables are created by the job's own code** (`CREATE TABLE IF NOT EXISTS` with column comments, or `ensure_*` functions), never by a one-off query, so a fresh environment builds itself on the first run.
- **Changing an existing table's columns:** update the `CREATE` (the declared schema). Add columns through Delta schema evolution on write; for a breaking change, rebuild gold (it's derived) or follow the RUNBOOK for silver. Delta's `DESCRIBE HISTORY` records every change per table, and the drift check in `dq_checks` (M10) fails a run whose environment doesn't match the code.
- **Names** follow [NAMING.md](NAMING.md). Simulated data is labeled. Every new table is tagged in `sql/gold/99_tags.sql` (`tests/sql/test_tag_coverage.py` fails otherwise).
- **Catalogs are never hard-coded**: `config.Names` in Python, `:catalog` in SQL, a `catalog` widget in notebooks.
- **Heavy payloads**: read incrementally (Auto Loader, watermarks), merge by key, cluster big tables (`CLUSTER BY`). Never `collect()` or `toPandas()` on unbounded data.
- **Tests**: unit tests in the module (`make check`), a local Spark test on tiny hand-made rows in `tests/spark/` (`make test-spark`). Mock only what is outside the repo (HTTP, the clock).

## 3. Run the whole job in dev

```bash
set -a; source .env; set +a
make deploy ENV=dev          # your own copy: [dev <you>] stockout_radar_pipeline
make run ENV=dev             # every task, including everyone else's
```

Add the new tasks to [resources/stockout_radar_pipeline.job.yml](../resources/stockout_radar_pipeline.job.yml) with their `depends_on`, and put the schedule there too: the job's schedule is code, paused outside prod. Re-run single tasks while iterating:

```bash
databricks bundle run -t dev --var notification_email="$TF_VAR_alert_email" --only <task>[,<task>] stockout_radar_pipeline
```

You're done with dev when a full run ends `SUCCESS`, `dq_checks` passes, a second run changes nothing it shouldn't, and the numbers match the source note.

## 4. Pull request

Commit on a short-lived branch with Conventional Commits, one logical change per commit (`feat(ingest): …`, `feat(bronze): …`, `feat(sql): …`). In the PR description, include:
- the source note from step 0,
- the dev run ID and what it measured (rows per layer, duration),
- anything you deliberately left out.

CI must pass all 7 checks. Then a **code owner** of the area reviews it (CODEOWNERS, M10): someone who knows the pipeline, never the author, and not just "an admin". Merge with rebase.

## 5. Staging validates it (automatic)

The merge runs `deploy.yml`: it deploys staging as `sp_stockout_radar_staging` and runs the **whole** job. The workflow is green only if the run ends `SUCCESS`, which covers your tasks, every other task, quality rules, gold row counts and reconciliation.

Then check what consumers see before you ask for a release:
- The `vw_*` views kept their columns: the app and analysts read only those.
- `ops.dq_results`, `ops.quarantine` and `ops.reconciliation` in `staging_supply_chain` look as expected.
- **(M10)** the consumer contract check in `dq_checks` asserts the columns of the views the app reads.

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
- [ ] Unit and local Spark tests; make check green
- [ ] Full dev run SUCCESS (run ID: …), re-run idempotent
- [ ] DECISIONS row; docs changed with the behavior
```

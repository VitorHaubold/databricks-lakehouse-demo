# Adding or changing a job

For a data engineer who writes PySpark and SQL. A job is a folder of numbered notebook and SQL steps plus one small settings file. The platform generates everything else: the Databricks job, the schemas and volumes, the run order and the checks.

Jobs live in a jobs repo, not in this platform repo. The worked example is `open_meteo`, a `source` job of the sample domain in [databricks-lakehouse-demo-jobs](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs). Who can change what: [GOVERNANCE.md](GOVERNANCE.md).

## 1. Folder layout

```
jobs/
  _generate.ipynb        run it after you add, rename or remove a step or a job
  open_meteo/
    settings.yml
    01_ingest.ipynb      fetch the API and land one JSON file per window
    02_bronze.ipynb      load the landed files as they are
    03_silver.ipynb      one row per location and day, with quality rules
    04_docs.sql          table comments and tags
```

- The folder name is the job name: lower case letters, digits and `_` (rule `job.name`).
- A step is `NN_<what>.ipynb` or `NN_<what>.sql`: two digits, lower case. Steps run in number order, and each one is a task named `<what>` (rules `step.name`, `step.number`, `step.task`, `step.ipynb`). Save notebooks as Jupyter (`.ipynb`), the workspace default.
- Only `settings.yml`, `README.md` and `contract.json` may sit next to the steps. Subfolders and dot files are ignored, so scratch work can live in a subfolder.
- `resources/jobs/<name>.job.yml` is generated. Never edit it by hand.

## 2. `settings.yml`

```yaml
description: "Open-Meteo API responses as landed JSON"
kind: source
run_after:
  - silver.sales_daily
```

| Key | Required | Rule |
|---|---|---|
| `description` | yes | Text. The job's description |
| `kind` | yes | `source`, `conformed` or `mart`: which namespaces the job gets |
| `schedule` | no | A Quartz cron string, in UTC, for example `"0 0 6 ? * MON"`. Not together with `run_after` |
| `run_after` | no | A list of table ids `<layer>.<table>`, layer `silver`, `conformed` or `ops`. Not together with `schedule` |

Any other key is an error. A job with neither `schedule` nor `run_after` runs only when you start it. Schedules and triggers are active only in prod; staging runs every job once through the pipeline run on each merge. `run_after` starts the job when a listed table changes. The generated orchestrator `<project>_pipeline` also runs the jobs in `run_after` order and ends with `dq_checks`.

### Kinds and namespace parameters

The job receives each namespace it may use as a job parameter: a widget in a notebook, a `:name` parameter in SQL. The catalogs are per layer and environment, so the values change with the environment and the step never does.

| Parameter | Value | Given to |
|---|---|---|
| `bronze` | `<env>_bronze.<job>` | `source` jobs |
| `landing` | `/Volumes/<env>_bronze/<job>/landing` | `source` jobs |
| `silver` | `<env>_silver.<domain>` | every job |
| `conformed` | `<env>_gold.<domain>` | `conformed` and `mart` jobs |
| `gold` | `<env>_gold.<job>` | `mart` jobs |
| `ops` | `<env>_ops.<domain>` | every job |

Every job also gets `env`, `domain`, `as_of_date` and `run_id`. A step that reads a parameter its kind doesn't get fails rule `table.kind_param`.

- **`source`** loads one external source into its own bronze schema (with a `landing` volume) and into silver. `open_meteo` and `m5` are sources.
- **`conformed`** builds dimensions shared by the marts, in the domain's gold schema. `conformed_dimensions` is one.
- **`mart`** builds one gold schema of facts and the `vw_*` views consumers read. `stockout_risk` is one, and its `contract.json` lists the columns and types the consumers rely on. `dq_checks` fails when one is missing.

## 3. Writing steps

### Notebooks

A notebook is a script that reads top to bottom. No `class`, no decorator and no helper function (rule `notebook.linear`); the only functions allowed are the two Spark calls for you, `merge_batch` and `simulate_series`. Use a loop when a step runs for a list.

The first code cell reads the parameters, with an empty default. A catalog name never appears in code, not even as a default (rule `catalog.hard_coded`). From `open_meteo/01_ingest.ipynb`:

```python
dbutils.widgets.text("bronze", "")
dbutils.widgets.text("silver", "")
dbutils.widgets.text("ops", "")
dbutils.widgets.text("landing", "")
dbutils.widgets.text("env", "")
dbutils.widgets.text("domain", "")
dbutils.widgets.text("run_id", "")
bronze = dbutils.widgets.get("bronze")
silver = dbutils.widgets.get("silver")
ops = dbutils.widgets.get("ops")
landing = dbutils.widgets.get("landing")
```

### Naming tables

Name every table through its namespace parameter, never a literal catalog and never a bare `layer.table` (rule `table.param`): under layer catalogs the bare name would resolve in the wrong catalog.

In a notebook, keep the name in a variable named after its parameter (`02_bronze.ipynb`, `03_silver.ipynb`):

```python
raw = f"{bronze}.open_meteo_daily"
daily = f"{silver}.weather_daily"
```

In SQL, use `IDENTIFIER(:param || '.table')` (`04_docs.sql`):

```sql
COMMENT ON TABLE IDENTIFIER(:bronze || '.open_meteo_daily') IS 'Open-Meteo archive API responses as landed: one row per file, with the daily values as arrays';
```

Or start the file with `USE IDENTIFIER(:gold);` and name that namespace's tables bare. A `USE` of anything but a parameter is refused, and a view's query can't read a parameter, so a view reads its own namespace's tables bare after the `USE`.

### Creating tables

- Create each table in the step that writes it, with `CREATE TABLE IF NOT EXISTS`, every column listed and a `COMMENT` on each (rule `table.param`). The platform reads these statements to build the table graph and the schema drift check. A column list built in Python, or a table made only by `saveAsTable` or `CREATE TABLE ... AS SELECT`, can't be read.
- Exactly one job creates each table (rule `ownership.one_owner`). Other jobs read it and list it in `run_after`.
- Upsert with `MERGE`, so a re-run gives the same table. Add a column by adding it to the `CREATE` and, for that one write, `.option("mergeSchema", "true")`.
- Never write `CREATE SCHEMA` or `CREATE VOLUME` in a step: the deploy creates them, and `resources/dev_house.sql` does in dev.

### Quality rules and the run log

`03_silver.ipynb` declares rules as SQL conditions that are true for a good row, checks the rows and logs the run. Both helpers ship in the wheel the job installs:

```python
rules = {
    "keys_not_null": "location_id IS NOT NULL AND weather_date IS NOT NULL",
    "precipitation_in_range": "precipitation_mm BETWEEN 0 AND 500",
}
good = check(session, ops, "silver.weather_daily", weather, rules, run_id)
...
log_run(spark, ops, run_id, "silver_weather_daily", rows, started)
```

`check` returns only the rows that pass every rule. Each bad row goes to `ops.quarantine` with the first rule it failed, and the counts of every rule go to `ops.dq_results`. `log_run` adds a row to `ops.pipeline_runs`.

### Incremental silver

A big silver table should handle only the bronze rows added since the last run. `03_silver.ipynb` reads bronze as a stream that stops when it has caught up and does the work in `foreachBatch`. Its checkpoint lives in the `checkpoints` volume of `ops`; deleting that folder reprocesses all of bronze. A small table needs no stream: read, transform, `check` and `MERGE`.

### Credentials

Never put a key in code, in `.env`, in a job parameter or in a log line. A source job that needs one reads it when it runs, from the scope `<domain>_<env>`:

```python
key = dbutils.secrets.get(scope=f"{domain}_{env}", key="<source_system>_<name>")
```

`open_meteo` needs no key; `m5` reads a Kaggle token this way. The key goes into the scope from a scratch notebook ([RUNBOOK.md](RUNBOOK.md), "Set or rotate a source API key").

## 4. Check it

From the jobs repo, with the platform checked out next to it (or the pinned wheel installed):

```bash
uv run --project ../databricks-lakehouse-demo lakehouse-validate jobs
uv run --project ../databricks-lakehouse-demo lakehouse-generate --jobs-root .
```

- `lakehouse-validate jobs` checks every rule above and prints each violation with its rule id and a fix.
- `lakehouse-generate --jobs-root .` writes `resources/` (the job files, the orchestrator and `dev_house.sql`). Commit what it writes. CI fails on a stale file.
- In the workspace, `jobs/_generate.ipynb` does the same: **Run all**, then **Commit & Push**.

## 5. Run it in dev

Dev is free: in the `dev_*` catalogs you can create and drop what you like. Staging and prod get only what committed code creates.

1. Create a branch of the jobs repo (a Git folder in the workspace, or a local clone).
2. Write the steps and `settings.yml`, then generate (section 4).
3. Once, run `resources/dev_house.sql` in the SQL editor. It creates your job's dev schemas and volumes, and running it again changes nothing.
4. Run steps one at a time. By hand a step has no job parameters: type each namespace into its widget (for example `silver` is `dev_silver.<domain>`).
5. Deploy and run the job: `databricks bundle deploy -t dev $BUNDLE_VARS`, then `databricks bundle run -t dev $BUNDLE_VARS <name>` ([RUNBOOK.md](RUNBOOK.md), "Run"). It is done in dev when the run ends `SUCCESS` and a second run changes nothing it shouldn't.

Never deploy to staging or prod by hand.

## 6. Promotion

1. **Pull request.** The jobs repo's CI runs the platform's `jobs-ci`: validate, generate with no diff, the bundle allow-list and the job tests. A code owner reviews it.
2. **Merge.** The platform deploys staging and runs the whole pipeline, which must end `SUCCESS`. If it fails, fix it with a new pull request. Staging is never edited by hand.
3. **Tag.** When staging is green, a `v*` tag goes on that commit. A reviewer approves the prod deploy.
4. **Prod.** The same commit deploys to prod. Your schedule or trigger now runs.

Details: [RUNBOOK.md](RUNBOOK.md), "Release to prod and roll back".

## 7. Existing jobs

The sample domain has one job of each kind to read: `m5` (a source with a secret, a wide bronze load and a reconciliation step), `open_meteo` (this guide's example), `conformed_dimensions` (plain SQL steps), and `stockout_risk` (a mart with a simulation notebook, SQL facts and a view, a gold checks step, a `contract.json` and an `analysis/` folder of queries).

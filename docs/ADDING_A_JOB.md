# Adding or changing a job

This guide is for a data engineer who writes PySpark and SQL in the Databricks workspace. You need no laptop and no knowledge of this repo. You write notebooks and SQL files, plus one small settings file. Everything else is generated.

Jobs live in their own repository, [`databricks-lakehouse-demo-jobs`](https://github.com/VitorHaubold/databricks-lakehouse-demo-jobs) (the jobs repo), not in the platform repo that holds this guide. Everywhere below, "the repository", the Git folder, `jobs/`, `resources/` and `databricks.yml` are the jobs repo's; promotion (pull request, staging, prod) happens there too.

Read [GOVERNANCE.md](GOVERNANCE.md) if you want to know who can change what.

## 1. What a job is

A job is one folder in `jobs/`. The folder name is the job name. It holds:
- steps: notebooks (`.ipynb`) and SQL files (`.sql`), named `NN_<what>`. They run one after another, in number order;
- one `settings.yml`.

```
jobs/
  _generate.ipynb              run this after you add, rename or remove a step
  fuel_prices/
    settings.yml
    01_land.ipynb              download the files
    02_bronze.ipynb            load them as they are
    03_silver.ipynb            clean and type them
  fuel_prices_monthly/
    settings.yml
    01_monthly.sql             aggregate them
```

| Where | What it is |
|---|---|
| `jobs/<name>/NN_<what>.ipynb` or `.sql` | A step (rules `step.name`, `step.number`, `step.task`, `step.ipynb`). Two digits, lower case, for example `01_land.ipynb`. Each step is one task of the job, so a failed step is retried on its own |
| `jobs/<name>/settings.yml` | The job's settings (next section) |
| `jobs/_generate.ipynb` | Writes the job definition for you |
| `resources/jobs/` | The generated job definitions. Never edit these by hand |

A job may have one step or ten. Its `kind` says which layers it writes (next section): a `source` job goes from a download to silver, a `mart` job builds one gold schema. Subfolders and files starting with a dot are ignored, so you can keep scratch work in a subfolder.

## 2. `settings.yml`

| Key | Required | Rule |
|---|---|---|
| `description` | yes | Text. It is the job's description and the comment of its schema |
| `kind` | yes | `source`, `conformed` or `mart`: which namespaces the job gets (below) |
| `schedule` | no | A Quartz cron string, in UTC. Not together with `run_after` |
| `run_after` | no | A list of table ids `<layer>.<table>`, where layer is `silver`, `conformed` or `ops`. Not together with `schedule` |

Any other key is an error (rules `settings.keys`, `settings.kind`, `settings.description`, `settings.trigger`, `settings.schedule`, `settings.run_after`).

The job gets each namespace it may use as a job parameter (a widget in a notebook, a `:name` parameter in SQL). The catalogs are per layer and environment (`<env>_bronze`, `<env>_silver`, `<env>_gold`, `<env>_ops`), so the values below change with the environment and the step never does:

| Parameter | Value | Who gets it |
|---|---|---|
| `bronze` | `<env>_bronze.<job>` | `source` jobs |
| `silver` | `<env>_silver.<domain>` | every job |
| `conformed` | `<env>_gold.<domain>` | `conformed` and `mart` jobs |
| `gold` | `<env>_gold.<job>` | `mart` jobs |
| `ops` | `<env>_ops.<domain>` | every job |
| `landing` | `/Volumes/<env>_bronze/<job>/landing` | `source` jobs |

Every job also gets `env`, `domain`, `as_of_date` and `run_id`. A step that reads a parameter its kind does not get fails the rule `table.kind_param`. A source job has its own bronze schema with a `landing` volume; a mart job has its own gold schema. A job with neither `schedule` nor `run_after` runs only when you start it by hand.

A source job that runs every Monday at 06:00:

```yaml
description: EIA weekly U.S. retail fuel prices
kind: source
schedule: "0 0 6 ? * MON"
```

A mart that runs when the tables it reads change:

```yaml
description: Weekly sales joined with fuel prices
kind: mart
run_after:
  - silver.sales_daily
  - conformed.dim_store
```

`run_after` starts the job when any listed table changes. On Free Edition it starts a few minutes after the change (a probe measured about 8 minutes on 2026-11-30).

Schedules and triggers run only in prod. In dev and staging they are paused. Staging runs every job once through the pipeline run on each merge.

## 3. Writing steps

### How a step should look

A notebook is a script that reads top to bottom, like the worked example in section 8. It is not an application.

- One cell per logical step or per table: read, transform, `check(...)`, write, `log_run(...)`. Start each cell with a short `#` comment that says what it does.
- No `class`, no decorator and no helper function. If two cells need the same code, write it twice. The only functions allowed are the two that Spark calls for you: `merge_batch(batch, batch_id)` for `foreachBatch` and `simulate_series(pdf)` for `applyInPandas`. Define one in the cell that uses it.
- Use a loop when the same step runs for a list (`for location in LOCATIONS:`, `for attempt in range(3):`) and keep the body inline.
- Raise `RuntimeError(f"...")` with a message that says what to check. Never put a secret in it.
- CI fails a notebook that breaks these rules (rule `notebook.linear`, checked by `lakehouse.validate`; run `uvx --from "lakehouse-platform @ <wheel URL in the jobs repo's pyproject.toml>" lakehouse-validate jobs` in the jobs repo on a laptop). `jobs/_generate.ipynb` is platform code and is excluded.

### Notebooks

- Save every notebook as Jupyter (`.ipynb`). This is the default format for new notebooks in the workspace, so you normally do nothing. If a notebook was created in source format (a `.py` file), the generator rejects it with "save it as Jupyter (.ipynb)". Create a new notebook in your Git folder and paste the cells into it. You can change your own default under your profile, **Settings**, **Developer**.
- Read the namespaces you use from their widgets, with an empty default. The job passes the values; never write a catalog name, not even as a default (rule `catalog.hard_coded`):

  ```python
  dbutils.widgets.text("silver", "")
  dbutils.widgets.text("env", "")
  silver = dbutils.widgets.get("silver")
  env = dbutils.widgets.get("env")
  ```

- Name every table you read or write through its namespace, kept in a variable named after its parameter: `f"{silver}.fuel_prices_weekly"`. A bare `silver.fuel_prices_weekly` is refused (rule `table.param`): with a catalog per layer it would resolve in the wrong catalog. A temporary view may be named bare.
- Create each table you write in the step that writes it, with `CREATE TABLE IF NOT EXISTS`, every column and a comment (rule `table.param`). Set the table name in a variable (any name works), or write it inline:

  ```python
  weekly = f"{silver}.fuel_prices_weekly"
  spark.sql(f"""
  CREATE TABLE IF NOT EXISTS {weekly} (
    week_start_date DATE NOT NULL COMMENT 'Monday the EIA week starts on',
    ...
  ) COMMENT '...'
  """)
  ```

  Write the column list out in full: a column list built in Python (`", ".join(...)`) cannot be read by the check that compares your code with the tables. A table made only with `saveAsTable`, `writeTo` or `CREATE TABLE ... AS SELECT` has no `CREATE` the check can read, so it is not allowed either. One exception exists, agreed with Vitor: a bronze table with hundreds of columns (the example domain has one with 702 day columns) is written with `saveAsTable` and left undeclared, with a comment saying why; the drift check skips it. Ask before you do the same.
- Upsert with `MERGE`, so a re-run gives the same table.
- Adding a column later: add it to the `CREATE` in the same pull request, and turn on schema evolution for that one write with `.option("mergeSchema", "true")`. Never turn it on for the whole session. Dropping or renaming a column is not automatic: ask Vitor.

### SQL steps

Name each table through its namespace parameter, `IDENTIFIER(:silver || '.fuel_prices_weekly')`, or start the file with `USE IDENTIFIER(:gold)` and name the tables of that namespace bare:

```sql
USE IDENTIFIER(:gold);

CREATE TABLE IF NOT EXISTS fuel_prices_monthly (...);
INSERT OVERWRITE fuel_prices_monthly
SELECT ... FROM IDENTIFIER(:silver || '.fuel_prices_weekly');
```

A bare `silver.fuel_prices_weekly`, a `USE` of anything but a parameter, or a bare name with no such `USE` is refused (rule `table.param`). A view's query cannot read a parameter: a view reads the tables of its own namespace bare, after the `USE`.

### Which schema

| Namespace | What goes in it |
|---|---|
| `landing` | Files, in the source job's volume. Staging and prod get it from the bundle, dev from `resources/dev_house.sql`, so no step ever writes `CREATE VOLUME` |
| `bronze` | What landed, as it came, plus `_ingest_ts`, `_ingest_date` and `_source_file`. Only the source job reads it |
| `silver` | Typed, de-duplicated rows, merged by key. Shared by the domain |
| `conformed` | Dimensions and facts shared by the marts, built by `conformed` jobs |
| `gold` | One schema per mart: aggregates and facts for consumers |

`silver` and `conformed` are shared by every job of the domain, so each table has exactly one owner (see the rules below). Other names follow [NAMING.md](NAMING.md).


### Quality rules

Check rows before you write them, and log what the step did. Both helpers come with the wheel the job installs:

```python
from datetime import UTC, datetime
from lakehouse.quality import check
from lakehouse.runtime import log_run

started = datetime.now(UTC)
good = check(spark, ops, "silver.fuel_prices_weekly", df, {
    "price_positive": "price > 0",
    "week_not_null": "week_start_date IS NOT NULL",
}, run_id)
# ... MERGE `good` into the table ...
log_run(spark, ops, run_id, "silver", good.count(), started)
```

`ops` is the job's `ops` widget (`ops = dbutils.widgets.get("ops")`).

`check` returns only the rows that pass every rule. Each bad row goes to `ops.quarantine` with the first rule it failed, and the counts of every rule go to `ops.dq_results`. A rule is a SQL condition that is true for a good row; NULL counts as bad. `log_run` adds one row to `ops.pipeline_runs`.

### Incremental silver

A big silver table should check and merge only the bronze rows that are new since its last run. Read bronze as a stream that stops when it has caught up, and do the work in `foreachBatch`. The one function is defined in the cell that starts the stream:

```python
def merge_batch(batch, batch_id):
    session = batch.sparkSession
    rows = batch.select(...)  # type the batch, as in any other step
    good = check(session, ops, "silver.weather_daily", rows, rules, run_id)
    ...  # latest row per key, then MERGE into the silver table


(spark.readStream.table(bronze)
    .writeStream.option("checkpointLocation", f"/Volumes/{ops.replace('.', '/')}/checkpoints/<name>")
    .trigger(availableNow=True).foreachBatch(merge_batch).start().awaitTermination())
```

Why: only new bronze rows are checked and merged, so a run with nothing new costs almost nothing. The checkpoint lives in the `checkpoints` volume of `ops`, under `<name>`; deleting that folder reprocesses all of bronze. The jobs repo's example jobs have full versions, including two streams into one table. A small table needs no stream: read bronze, transform, `check`, and `MERGE` the rows that changed, one cell per table.

## 4. Credentials

Never put a key in code, in `.env`, in a job parameter or in a log line. A notebook reads it when it runs:

```python
key = dbutils.secrets.get(scope=f"acme_{env}", key="<job>_<name>")
```

Name the key after your job, for example `fred_api_key`. The scope is `<domain>_<env>`. A source job reads its token this way, only when it needs to download. The key goes into the scope from a scratch notebook in your user folder (dev) or from a workspace admin (staging and prod). The steps are in the [RUNBOOK](RUNBOOK.md), "Set or rotate a source API key".

Never commit notebook output. The Git folder's default is to not commit it.

## 5. Run it in dev

Dev is free. In the `dev_*` catalogs you can create, change and drop what you like, by hand or in code. Staging and prod get only what your committed code creates.

1. In the workspace, create a Git folder from the jobs repo and a branch from `main` (**Git** next to the folder name, **Create Branch**).
2. Write your steps and `settings.yml` in `jobs/<name>/`.
3. Open `jobs/_generate` and click **Run all**. It writes the job definition under `resources/jobs/`, and `resources/dev_house.sql`. Open that file in the SQL editor and run it once: it creates your job's dev schemas and volumes, and running it again changes nothing. Never put a `CREATE SCHEMA` or `CREATE VOLUME` in a step. In staging and prod the deploy creates them.
4. Run your notebooks and SQL one at a time. Run by hand, a step has no job parameters: type each namespace into its widget or SQL parameter (for example `silver` is `dev_silver.<domain>`).
5. Run `jobs/_generate` again each time you add, rename or remove a step or a job.
6. In the Git dialog, **Commit & Push**.
7. Open `databricks.yml` and the **Deployments** panel, choose the target **dev**, and click **Deploy**. Then open **Jobs** and run `[dev <your user>] <name>`. Never deploy to `staging` or `prod` from here.

You are done in dev when the job run ends `SUCCESS` and a second run changes nothing it should not.

## 6. The three rules

1. **One owner per table** (rule `ownership.one_owner`). Exactly one job holds a table's `CREATE`. Other jobs may write to it, never redefine it. If two jobs create the same table, the generator and CI fail and name both.
2. **One ingestion per source.** One job downloads a source. Every other job reads that job's silver tables.
3. **Shared writers don't collide.** Several jobs may write one table only if they never run at the same time, or each writes its own slice (a partition or a key range). Say so in a comment next to the table's `CREATE`.

## 7. Promotion

1. **Pull request.** Open it on GitHub, in the jobs repo. Its CI runs the checks (the platform's reusable `jobs-ci`). A stale generated file fails and prints the content to paste. A code owner reviews it (the jobs repo's CODEOWNERS); it is never the author.
2. **Merge.** CI deploys staging. It creates the storage your job needs (for example the landing volume), then runs the pipeline once, including your job. The run must end `SUCCESS`. If it fails, fix it with a new pull request. Staging is never edited by hand.
3. **Release tag.** When staging is green, a tag `v*` goes on that commit. Vitor approves the prod deploy.
4. **Prod.** CI deploys the same commit. Your schedule or trigger now runs.

Nobody runs anything as the staging or prod service principals. See [GOVERNANCE.md](GOVERNANCE.md), "Promotion", and [RUNBOOK.md](RUNBOOK.md), "Infrastructure changes are applied by CI".

## 8. Worked example: fuel prices

Two jobs: a source job that downloads the weekly U.S. retail gasoline and diesel prices from Kaggle into bronze and silver, and a mart that builds a monthly table from them. The dataset is public: no Kaggle key is needed.

In the repo each notebook below is an `.ipynb` file. They are shown here as Python with `# cell` between cells. Create one notebook cell per block.

### `jobs/fuel_prices/settings.yml`

```yaml
description: EIA weekly U.S. retail gasoline and diesel prices from Kaggle
kind: source
schedule: "0 0 6 ? * MON"
```

### `jobs/fuel_prices/01_land.ipynb`

```python
%pip install kagglehub
# cell
dbutils.widgets.text("landing", "")
target_dir = dbutils.widgets.get("landing")
# cell
import os
import shutil

import kagglehub

# Download to the local cache, then copy each CSV into the volume.
path = kagglehub.dataset_download("mruanova/us-gasoline-and-diesel-retail-prices-19952021")
for name in os.listdir(path):
    if name.endswith(".csv"):
        shutil.copy(os.path.join(path, name), os.path.join(target_dir, name))
        print(f"copied {name} to {target_dir}")

display(dbutils.fs.ls(target_dir))
```

### `jobs/fuel_prices/02_bronze.ipynb`

```python
dbutils.widgets.text("bronze", "")
dbutils.widgets.text("landing", "")
target_dir = dbutils.widgets.get("landing")
# cell
bronze = dbutils.widgets.get("bronze")
raw = f"{bronze}.fuel_prices_weekly"
PRICE_COLUMNS = ["A1", "A2", "A3", "R1", "R2", "R3", "M1", "M2", "M3", "P1", "P2", "P3", "D1"]

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {raw} (
  Date STRING COMMENT 'Week start as MM/dd/yyyy, as published',
  A1 STRING, A2 STRING, A3 STRING, R1 STRING, R2 STRING, R3 STRING,
  M1 STRING, M2 STRING, M3 STRING, P1 STRING, P2 STRING, P3 STRING, D1 STRING,
  _ingest_ts TIMESTAMP COMMENT 'When the row was loaded',
  _ingest_date DATE COMMENT 'Load date: the partition column',
  _source_file STRING COMMENT 'The landing file the row came from'
)
PARTITIONED BY (_ingest_date)
COMMENT 'EIA weekly U.S. retail fuel prices, as landed'
""")
# cell
from pyspark.sql import functions as F

csv_schema = "Date STRING, " + ", ".join(f"{c} STRING" for c in PRICE_COLUMNS)

landed = (
    spark.read.option("header", True)
    .schema(csv_schema)
    .csv(target_dir)
    .withColumn("_ingest_ts", F.current_timestamp())
    .withColumn("_ingest_date", F.current_date())
    .withColumn("_source_file", F.col("_metadata.file_path"))
)

# Files already in bronze are not loaded again.
loaded = spark.table(raw).select("_source_file").distinct()
new_rows = landed.join(loaded, "_source_file", "left_anti")
count = new_rows.count()  # before the write, which makes the anti-join empty

(
    new_rows.select(spark.table(raw).columns)
    .write.mode("append")
    .partitionBy("_ingest_date")
    .saveAsTable(raw)
)
print(f"loaded {count:,} new rows into {raw}")
```

### `jobs/fuel_prices/03_silver.ipynb`

```python
dbutils.widgets.text("bronze", "")
dbutils.widgets.text("silver", "")
bronze = dbutils.widgets.get("bronze")
silver = dbutils.widgets.get("silver")
# cell
raw = f"{bronze}.fuel_prices_weekly"
weekly_table = f"{silver}.fuel_prices_weekly"

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {weekly_table} (
  week_start_date DATE NOT NULL COMMENT 'Monday the EIA week starts on',
  gasoline_all_usd_per_gallon DECIMAL(6, 3) COMMENT 'All grades (EIA A1), USD per gallon',
  gasoline_regular_usd_per_gallon DECIMAL(6, 3) COMMENT 'Regular (EIA R1), USD per gallon',
  diesel_usd_per_gallon DECIMAL(6, 3) COMMENT 'On-highway diesel (EIA D1), USD per gallon',
  _updated_ts TIMESTAMP COMMENT 'When this row was last inserted or changed'
) COMMENT 'EIA weekly U.S. retail fuel prices, one row per week'
""")
# cell
from delta.tables import DeltaTable
from pyspark.sql import Window
from pyspark.sql import functions as F

PRICE = "decimal(6,3)"

# The latest load of each week wins; text becomes typed values.
latest_first = Window.partitionBy("Date").orderBy(F.col("_ingest_ts").desc())
weekly = (
    spark.table(raw)
    .withColumn("_rank", F.row_number().over(latest_first))
    .filter("_rank = 1")
    .select(
        F.to_date("Date", "MM/dd/yyyy").alias("week_start_date"),
        F.col("A1").cast(PRICE).alias("gasoline_all_usd_per_gallon"),
        F.col("R1").cast(PRICE).alias("gasoline_regular_usd_per_gallon"),
        F.col("D1").cast(PRICE).alias("diesel_usd_per_gallon"),
    )
    .filter(F.col("week_start_date").isNotNull())
    .withColumn("_updated_ts", F.current_timestamp())
)
# cell
VALUES = ["gasoline_all_usd_per_gallon", "gasoline_regular_usd_per_gallon", "diesel_usd_per_gallon"]
changed = " OR ".join(f"t.{c} IS DISTINCT FROM s.{c}" for c in VALUES)

(
    DeltaTable.forName(spark, weekly_table).alias("t")
    .merge(weekly.alias("s"), "t.week_start_date = s.week_start_date")
    .whenMatchedUpdate(
        condition=changed,
        set={**{c: f"s.{c}" for c in VALUES}, "_updated_ts": "s._updated_ts"},
    )
    .whenNotMatchedInsertAll()
    .execute()
)
display(spark.sql(f"SELECT count(*) AS weeks, min(week_start_date), max(week_start_date) FROM {weekly_table}"))
```

### `jobs/fuel_prices_monthly/settings.yml`

```yaml
description: EIA U.S. retail fuel prices by month
kind: mart
run_after:
  - silver.fuel_prices_weekly
```

### `jobs/fuel_prices_monthly/01_monthly.sql`

This step is SQL, to show the other kind of step. The mart's own gold schema is `:gold`; it reads the source's silver table through `:silver`.

```sql
USE IDENTIFIER(:gold);

CREATE TABLE IF NOT EXISTS fuel_prices_monthly (
  month_start_date DATE NOT NULL COMMENT 'First day of the month',
  gasoline_regular_avg_usd DECIMAL(6, 3) COMMENT 'Average regular gasoline price over the month''s weeks',
  diesel_avg_usd DECIMAL(6, 3) COMMENT 'Average diesel price over the month''s weeks',
  weeks INT COMMENT 'EIA weeks that start in the month',
  gasoline_regular_mom_pct DOUBLE COMMENT 'Change of the regular gasoline average against the previous month, in percent',
  _updated_ts TIMESTAMP COMMENT 'When this row was last inserted or changed'
) COMMENT 'EIA U.S. retail fuel prices, one row per month';

MERGE INTO fuel_prices_monthly AS t
USING (
  SELECT
    month_start_date,
    gasoline_regular_avg_usd,
    diesel_avg_usd,
    weeks,
    CAST(round((gasoline_regular_avg_usd / lag(gasoline_regular_avg_usd) OVER (ORDER BY month_start_date) - 1) * 100, 2) AS DOUBLE) AS gasoline_regular_mom_pct,
    current_timestamp() AS _updated_ts
  FROM (
    SELECT
      trunc(week_start_date, 'month') AS month_start_date,
      CAST(avg(gasoline_regular_usd_per_gallon) AS DECIMAL(6, 3)) AS gasoline_regular_avg_usd,
      CAST(avg(diesel_usd_per_gallon) AS DECIMAL(6, 3)) AS diesel_avg_usd,
      CAST(count(*) AS INT) AS weeks
    FROM IDENTIFIER(:silver || '.fuel_prices_weekly')
    GROUP BY 1
  )
) AS s
ON t.month_start_date = s.month_start_date
WHEN MATCHED AND (
  t.gasoline_regular_avg_usd IS DISTINCT FROM s.gasoline_regular_avg_usd
  OR t.diesel_avg_usd IS DISTINCT FROM s.diesel_avg_usd
  OR t.weeks IS DISTINCT FROM s.weeks
  OR t.gasoline_regular_mom_pct IS DISTINCT FROM s.gasoline_regular_mom_pct
) THEN UPDATE SET
  t.gasoline_regular_avg_usd = s.gasoline_regular_avg_usd,
  t.diesel_avg_usd = s.diesel_avg_usd,
  t.weeks = s.weeks,
  t.gasoline_regular_mom_pct = s.gasoline_regular_mom_pct,
  t._updated_ts = s._updated_ts
WHEN NOT MATCHED THEN INSERT *;
```

### The steps

1. **Build it.** In your Git folder, on a new branch, create `jobs/fuel_prices/` and `jobs/fuel_prices_monthly/` with the six files above.
2. **Dev house.** Open `jobs/_generate` and click **Run all**, then run the generated `resources/dev_house.sql` once in the SQL editor. It creates `dev_bronze.fuel_prices` with its `landing` volume and `dev_gold.fuel_prices_monthly`.
3. **Run it in dev.** Run the steps one at a time and check each table.
4. **Commit & Push.** Use the Git dialog, in the Git folder of the jobs repo. The commit holds your six files and the generated files under `resources/`.
5. **Deploy and run in dev.** **Deployments**, target **dev**, **Deploy**. Run `[dev <your user>] fuel_prices`, then `fuel_prices_monthly`, from **Jobs**. Each must end `SUCCESS`.
6. **Pull request.** Open it on GitHub, in the jobs repo. Wait for its CI and the review.
7. **Merge.** The jobs repo's deploy creates the schemas and the `landing` volume in staging, deploys, and runs the pipeline including both jobs. It must end `SUCCESS`.
8. **Tag and approve.** The release tag goes on the commit, and Vitor approves the prod deploy. From then on `fuel_prices` runs every Monday at 06:00 UTC in prod, `fuel_prices_monthly` runs after it, and `prod_gold.fuel_prices_monthly.fuel_prices_monthly` fills.

## 9. Existing jobs

Read them as examples: the jobs repo's `jobs/` folder holds a source job with a download and a secret, a bronze load of several tables, incremental silver and a reconciliation step; one with an API client and an incremental silver stream; conformed dimensions as plain SQL steps with `run_after` on the silver tables they read; and a datamart with a simulation notebook, SQL facts and a view, a gold checks step that fails the job on stale gold, a `contract.json` for the consumer app and an `analysis/` folder of example queries.

Two things beyond a plain job: a job folder may hold a `contract.json` (a table or view to the columns and types a consumer reads; the pipeline's last task, `dq_checks`, fails when one is missing or retyped), and every step receives the job parameter `as_of_date` next to the namespaces (a notebook reads it as a widget).

# datamarts.stockout_risk

## Purpose
The stockout-risk datamart's Python ETL: the weekly-review (s, S) inventory simulation as pure pandas functions (`simulation.py`), the DDL of the two SIMULATED silver tables it writes, and the tasks `simulate_inventory` and `dq_checks` (which checks this mart's gold and the run's rule results). The simulation knows nothing about Spark, table names or where sales come from; the task wraps it in `applyInPandas`. The mart also owns its gold SQL (`sql/`), a PySpark notebook (`notebooks/`) and its job (`job.yml`), described under Gold SQL below.

## Public entry
`__init__.py` exports:
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` with `simulate_inventory`. `dq_checks` is exported below as a `CHECK_TASKS` entry, which `lakehouse.tasks` binds to the declarations.
- `dq_checks(ctx, declared=None, contract=None) -> int`: fails the run on a failed rule of the run, stale gold, a wrong gold row count, a table whose columns differ from `declared` (`schema drift ...`) or a table or view that breaks `contract` (`contract ...`), in one `RuntimeError`. Without `declared` and `contract` only the rule and gold checks run.
- `DECLARED`: the columns of the two `sim_` silver tables, keyed `schema.table`. The tables of `sql/*.sql` and the notebook are read from those files by `lakehouse.tasks`. Views are not listed: they are re-created every run.
- `CHECK_TASKS`: `{"dq_checks": dq_checks}`; `lakehouse.tasks` binds the merged declarations and the contract to it.
- `CONTRACT`: `contract.json`, the columns and types the app reads from `stockout_risk.vw_stockout_risk_latest` and `ops.pipeline_runs`, `dq_results`, `quarantine` and `reconciliation`.
- `TABLES`: silver table specs of `sim_inventory_daily` and `sim_purchase_orders`.
- `SimParams`: frozen dataclass with the policy parameters (defaults below).
- `simulate_inventory(sales, params) -> DataFrame`: daily opening, received, sold, lost and closing units for one series (`store_id, item_id, sales_date, units_sold` in; dates must be consecutive).
- `simulate_purchase_orders(sales, params) -> DataFrame`: purchase orders for the same series, including orders whose arrival is after the last sales date.
- `INVENTORY_SCHEMA`, `PURCHASE_ORDER_SCHEMA`: Spark DDL strings matching the output columns, for `applyInPandas`.

## Gold SQL, notebook and job
The facts, the view and the example queries run on a serverless SQL warehouse in the job `mart_stockout_risk`; it reads silver tables and the conformed dimensions (built earlier by the job `conformed_dimensions`) and knows nothing about Python modules.
- `sql/NN_<table>.sql`: one file per table, numbered in run order (`04_fact_sales_daily` to `09_vw_stockout_risk_latest`). `sql/analysis/*.sql`: example queries on the mart with two-part names and no parameters; they are not part of the job. `sql/99_tags.sql`: the tags of the mart's tables, view and the two `sim_` silver tables (Databricks only, task `stockout_risk_tags`).
- `notebooks/gold_fact_stockout_risk_store.ipynb`: the PySpark notebook task `gold_fact_stockout_risk_store`. It reads the catalog from a `catalog` widget (never hard-coded), names the table it writes in a `target = f"{catalog}.<schema>.<table>"` line, and has a local test in `tests/spark/test_notebooks.py`. Shared logic stays in the Python packages.
- `job.yml`: the job `mart_stockout_risk`; paths in it are relative to the file. The orchestrator `stockout_radar_pipeline` runs it after the dimensions and before `dq_checks`.
- The first statement of every SQL file is `USE IDENTIFIER(:catalog || '.stockout_risk');`. Other schemas are referenced by two-part names (`silver.sales_daily`, `conformed.dim_store`). Parameters are only `:catalog` and `:as_of_date`. Never put a `;` inside a string literal or comment: the local test harness splits statements on a semicolon at the end of a line.
- Full-history facts are rebuilt on each run: `CREATE TABLE IF NOT EXISTS name (columns, each with COMMENT) USING DELTA [CLUSTER BY (...)] COMMENT '...';` followed by `INSERT OVERWRITE name SELECT ...;`. A column change: see the RUNBOOK, "Change a table's columns". Facts add `CLUSTER BY (store_id, item_id)` (`fact_weather_daily`: `CLUSTER BY (state_id)`). The `SELECT` lists columns in the DDL order.
- Snapshot facts (`fact_demand_forecast`, `fact_stockout_risk`) keep one snapshot per as-of day: `CREATE TABLE IF NOT EXISTS ...;` then `MERGE INTO name USING (WITH ... SELECT ...) ON <keys> WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *;`. Snapshots of other as-of days accumulate, a re-run for the same as-of day replaces its rows, and nothing is deleted. Keys: `(as_of_date_key, forecast_date_key, store_id, item_id)` and `(as_of_date_key, store_id, item_id)`.
- The as-of day is `COALESCE(TRY_CAST(NULLIF(:as_of_date, '') AS DATE), (SELECT max(sales_date) FROM silver.sales_daily))`. Each statement computes it in its own CTE: no session variables or temp views.
- Missing days count as 0 units: a series without a `sales_daily` row on a day of a window sold 0 that day (as in the simulation's gap fill). Means divide by the window length (28, 56, 8 per weekday), and the residual std runs over a `sequence` date grid times the series, left-joined to sales.
- `fact_stockout_risk.top_reason` is NULL for low risk (`p_stockout < 0.3`); medium and high take the first match of delayed_po, demand_spike, no_inbound, low_cover. `on_hand_units` is 0 when the simulation has no row for the series on the as-of day, so `p_stockout` is never NULL.
- `vw_stockout_risk_latest` is `CREATE OR REPLACE VIEW name (cols with COMMENT) COMMENT '...' AS SELECT ...` and shows only `max(as_of_date_key)` of `fact_stockout_risk`.
- `fact_sales_daily.revenue = units_sold * sell_price` (NULL when the week has no price). `fact_inventory_daily` and `fact_stockout_risk` carry `data_source`. Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`).
- Every table, view and column has a `COMMENT`, carried by the DDL. `99_tags.sql` sets `layer`, `source` and `simulated` (`true` for `sim_*`, `fact_inventory_daily`, `fact_stockout_risk`, `fact_stockout_risk_store` and `vw_stockout_risk_latest`); a new table needs a line there (`tests/sql/test_tag_coverage.py` fails otherwise).
- Tests: `tests/spark/test_gold.py` (base facts), `test_gold_risk.py` (forecast, risk, view; expected values from the formulas in Python), `test_gold_analysis.py` (each example query returns rows) and `test_notebooks.py` run these files on local Spark with hand-made rows through the `run_gold_sql` fixture, which replaces the `USE IDENTIFIER(...)` line and `:as_of_date` in the text because local Spark does not bind named parameters (`UNBOUND_SQL_PARAMETER`).

## Depends on
`lakehouse.config`, `lakehouse.quality`, `lakehouse.silver`, `lakehouse.runtime`; `simulation.py` depends on nothing in this repo.

## Must not
- In `simulation.py`: import Spark, `lakehouse`, `sources`, `requests` or any other module of this repo; do any I/O, read the clock or environment variables; use unseeded randomness. Every draw comes from `default_rng(crc32("store|item"))`, called in a fixed order, so adding days never changes earlier results.
- Import any source or `lakehouse.tasks`.
- Write bronze tables, conformed dimensions or the other source's silver tables from SQL.
- Hard-code a catalog name, add a SQL parameter other than `:catalog` and `:as_of_date`, or use a table or column without a `COMMENT`.
- Read environment variables or job parameters (`lakehouse.tasks` passes everything in through the `TaskContext`).

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | The `sim_inventory_daily` and `sim_purchase_orders` DDL copies the column names and types of `simulation.INVENTORY_SCHEMA` and `PURCHASE_ORDER_SCHEMA`; change both together. | Silver must not import `simulation`; the tables still need comments in DDL. |
| 2026-11-28 | Defaults: review on Monday, lead time 2-5 days drawn once per series, 5% of orders delayed 3-7 days, z = 1.0, 28-day demand window. | DESIGN §7: realistic, simple to explain. |
| 2026-11-28 | Reorder point s = ceil(mean*(7+L) + z*std*sqrt(7+L)); order-up-to S = s + ceil(mean*7); mean and population std over the previous 28 days. | Standard periodic-review (s, S): between reviews the stock must cover the review period plus the lead time. |
| 2026-11-28 | Warm start: day 0 opens with S computed from the first 7 days of sales. | The policy needs a starting stock; the first week of demand is the only data available on day 0. |
| 2026-11-28 | Sales are treated as demand; stock received at the start of its actual arrival date. | M5 has no stockout data, so observed sales stand in for demand. |
| 2026-11-28 | `simulate_inventory` first builds every series on every day from the global first to the global last sales date, with `units_sold = 0` for missing days. | The pure simulation rejects date gaps, and a quarantined sales row leaves one; a missing day counts as no demand. |
| 2026-11-28 | `simulate_inventory` writes nothing (returns 0) when both sim tables have rows and the last Delta commit of `sim_inventory_daily` is not older than `max(_updated_ts)` of `silver.sales_daily`. A change to the simulation code alone does not re-simulate: empty the two sim tables first. | A re-run of the job must add no Delta version; the full overwrite is the only write of these tables. |
| 2026-11-28 | `dq_checks` runs last with `run_if: ALL_DONE` (since 2026-11-29 it also checks schema drift and the consumer contract, see below). It reads the `ops.dq_results` rows of its own `run_id`, the latest as-of day of `stockout_risk.fact_stockout_risk` and its row count, and the series count of silver sales; `quality.evaluate_run` turns them into messages and the task raises one `RuntimeError` joining them. The expected sales day is `--as-of-date` (the job passes its `as_of_date` parameter) or, when empty, `max(sales_date)`. | A failed rule, stale gold or a wrong row count must fail the run, even when an earlier task failed; a re-run with no new rows records no rules and checks only the gold counts. |
| 2026-11-29 | The mart's facts, view and `fact_stockout_risk_store` notebook run in the job `mart_stockout_risk`, after the job `conformed_dimensions`; the orchestrator passes its own run id to every job so `dq_checks` finds the rule rows of the whole run. | One job per source and mart (M10); `dq_checks` reads `ops.dq_results` by run id. |
| 2026-11-29 | `contract.json` is owned by the mart and lists what the app relies on, not every column of the objects; extra columns pass. `frontend/src/lib/server/contract.test.ts` checks the app's queries and row types against it. | The producer can add columns freely; a removed or retyped one that the app reads fails `dq_checks` before a user sees it. |

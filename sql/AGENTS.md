# sql

## Purpose
The gold layer as SQL files, run by the job's SQL tasks on a serverless SQL warehouse, plus example queries. `sql/gold/` files are numbered in run order; `sql/analysis/` holds example queries that are not part of the job. It knows nothing about Python modules: it reads silver tables and writes gold tables.

## Conventions
- The first statement of every gold file is `USE IDENTIFIER(:catalog || '.stockout_radar_gold');`. Other schemas are referenced by two-part names (`stockout_radar_silver.sales_daily`).
- Parameters are only `:catalog` and `:as_of_date`. Never put a `;` inside a string literal or comment: the local test harness splits statements on a semicolon at the end of a line.
- Dims and full-history facts are rebuilt on each run: `CREATE TABLE IF NOT EXISTS name (columns, each with COMMENT) USING DELTA [CLUSTER BY (...)] COMMENT '...';` followed by `INSERT OVERWRITE name SELECT ...;`. A column change needs the table dropped once (dev: by hand; staging/prod: Vitor). Facts add `CLUSTER BY (store_id, item_id)` (`fact_weather_daily`: `CLUSTER BY (state_id)`). The `SELECT` lists columns in the DDL order.
- Snapshot facts (`fact_demand_forecast`, `fact_stockout_risk`) keep one snapshot per as-of day: `CREATE TABLE IF NOT EXISTS ...;` then `MERGE INTO name USING (WITH ... SELECT ...) ON <keys> WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *;`. Snapshots of other as-of days accumulate, a re-run for the same as-of day replaces its rows, and nothing is deleted. Keys: `(as_of_date_key, forecast_date_key, store_id, item_id)` and `(as_of_date_key, store_id, item_id)`.
- The as-of day is `COALESCE(TRY_CAST(NULLIF(:as_of_date, '') AS DATE), (SELECT max(sales_date) FROM stockout_radar_silver.sales_daily))`. Each statement computes it in its own CTE: no session variables or temp views.
- Missing days count as 0 units: a series without a `sales_daily` row on a day of a window sold 0 that day (as in the simulation's gap fill). Means divide by the window length (28, 56, 8 per weekday), and the residual std runs over a `sequence` date grid times the series, left-joined to sales.
- `fact_stockout_risk.top_reason` is NULL for low risk (`p_stockout < 0.3`); medium and high take the first match of delayed_po, demand_spike, no_inbound, low_cover.
- `fact_stockout_risk.on_hand_units` is 0 when the simulation has no row for the series on the as-of day, so `p_stockout` is never NULL.
- `vw_stockout_risk_latest` is `CREATE OR REPLACE VIEW name (cols with COMMENT) COMMENT '...' AS SELECT ...` and shows only `max(as_of_date_key)` of `fact_stockout_risk`.
- Every table, view and column has a `COMMENT`. Gold DDL carries its own comments. `98_comments.sql` comments the five bronze tables (created by streams, so they have no DDL) with `COMMENT ON TABLE` and `ALTER TABLE ... ALTER COLUMN ... COMMENT`; the 702 day columns of `m5_sales_wide` are described in its table comment, not one by one. Silver and ops tables have comments in their DDL.
- `99_tags.sql` sets the Unity Catalog tags `layer` (bronze, silver, gold, ops), `source` (m5, open_meteo, simulation, pipeline) and `simulated` (`true` for `sim_*`, `fact_inventory_daily`, `fact_stockout_risk` and `vw_stockout_risk_latest`) on every project table and the view with `ALTER TABLE|VIEW <schema>.<name> SET TAGS (...)`. A new table needs a line there.
- `98` and `99` are Databricks only: local Spark can't run `SET TAGS`, so they run in the job (tasks `gold_comments`, then `gold_tags`, after every task that creates a table) and are not in the local gold tests.
- `sql/analysis/*.sql` are example queries on gold with two-part names (`stockout_radar_gold.<table>`) and no parameters. They are not part of the job.
- `dim_date.date_key = CAST(date_format(calendar_date, 'yyyyMMdd') AS INT)`; `event_name = event_name_1`, `event_type = event_type_1`; `day_of_week = dayofweek(calendar_date)` (1 = Sunday); `is_weekend` for Saturday and Sunday.
- `fact_sales_daily.revenue = units_sold * sell_price` (NULL when the week has no price).
- `fact_inventory_daily` and `fact_stockout_risk` carry `data_source`.
- Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`).

## Must not
- Write bronze, silver or ops tables.
- Hard-code a catalog name or add a parameter other than `:catalog` and `:as_of_date`.
- Use a table or column without a `COMMENT`.

## Tests
`tests/spark/test_gold.py` (dims and base facts) and `tests/spark/test_gold_risk.py` (forecast, risk, view; expected values from the formulas in Python) run the files on local Spark with hand-made silver rows. Local Spark does not bind named parameters (`UNBOUND_SQL_PARAMETER`, and `IDENTIFIER` rejects a concatenated parameter as not constant), so the `run_gold_sql` fixture in `tests/spark/conftest.py` replaces `USE IDENTIFIER(:catalog || '.stockout_radar_gold')` and `:as_of_date` in the text; the files keep the parameters. `tests/spark/test_gold_analysis.py` runs each `sql/analysis` query on the gold files built from hand-made rows and checks that it returns rows. `tests/sql/test_tag_coverage.py` (no Spark) checks that every table the gold files create, every bronze source, every silver table and both `sim_` tables appear in a `SET TAGS` statement of `99_tags.sql`. Run the Spark tests with `make test-spark`.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Tables are created once with `CREATE TABLE IF NOT EXISTS name (cols) USING DELTA ...` and refilled each run with `INSERT OVERWRITE name SELECT ...`, not with `CREATE OR REPLACE TABLE ... (cols) ... AS SELECT`. | Measured locally (pyspark 4.2, delta-spark 4.4): a column list in a Replace Table As Select is rejected ("Schema may not be specified in a Replace Table As Select (RTAS) statement"). `INSERT OVERWRITE` replaces the rows in one Delta commit, so readers such as the app never see an empty table, and the DDL comments stay. |
| 2026-11-28 | `fact_sales_daily` left-joins `calendar_days` to find the week of a sale, and the date key comes from `sales_date`. | A sale on a day missing from the calendar keeps its row (price NULL) instead of vanishing. |

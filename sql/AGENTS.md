# sql

## Purpose
The gold layer as SQL files, run by the job's SQL tasks on a serverless SQL warehouse, plus example queries. `sql/gold/` files are numbered in run order; `sql/analysis/` holds example queries that are not part of the job. It knows nothing about Python modules: it reads silver tables and writes gold tables.

## Conventions
- The first statement of every gold file is `USE IDENTIFIER(:catalog || '.stockout_radar_gold');`. Other schemas are referenced by two-part names (`stockout_radar_silver.sales_daily`).
- Parameters are only `:catalog` and `:as_of_date`. Never put a `;` inside a string literal or comment: the local test harness splits statements on a semicolon at the end of a line.
- Dims and full-history facts are rebuilt on each run: `CREATE TABLE IF NOT EXISTS name (columns, each with COMMENT) USING DELTA [CLUSTER BY (...)] COMMENT '...';` followed by `INSERT OVERWRITE name SELECT ...;`. A column change needs the table dropped once (dev: by hand; staging/prod: Vitor). Facts add `CLUSTER BY (store_id, item_id)` (`fact_weather_daily`: `CLUSTER BY (state_id)`). The `SELECT` lists columns in the DDL order.
- Every table and every column has a `COMMENT`.
- `dim_date.date_key = CAST(date_format(calendar_date, 'yyyyMMdd') AS INT)`; `event_name = event_name_1`, `event_type = event_type_1`; `day_of_week = dayofweek(calendar_date)` (1 = Sunday); `is_weekend` for Saturday and Sunday.
- `fact_sales_daily.revenue = units_sold * sell_price` (NULL when the week has no price).
- `fact_inventory_daily` and `fact_stockout_risk` carry `data_source`.
- Everything simulated is labeled (`sim_` tables, `data_source = 'SIMULATED'`).

## Must not
- Write bronze, silver or ops tables.
- Hard-code a catalog name or add a parameter other than `:catalog` and `:as_of_date`.
- Use a table or column without a `COMMENT`.

## Tests
`tests/spark/test_gold.py` runs the files on local Spark with hand-made silver rows. Local Spark does not bind named parameters (`UNBOUND_SQL_PARAMETER`, and `IDENTIFIER` rejects a concatenated parameter as not constant), so its `run_gold_sql` helper replaces `USE IDENTIFIER(:catalog || '.stockout_radar_gold')` and `:as_of_date` in the text; the files keep the parameters. Run it with `make test-spark`.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Tables are created once with `CREATE TABLE IF NOT EXISTS name (cols) USING DELTA ...` and refilled each run with `INSERT OVERWRITE name SELECT ...`, not with `CREATE OR REPLACE TABLE ... (cols) ... AS SELECT`. | Measured locally (pyspark 4.2, delta-spark 4.4): a column list in a Replace Table As Select is rejected ("Schema may not be specified in a Replace Table As Select (RTAS) statement"). `INSERT OVERWRITE` replaces the rows in one Delta commit, so readers such as the app never see an empty table, and the DDL comments stay. |
| 2026-11-28 | `fact_sales_daily` left-joins `calendar_days` to find the week of a sale, and the date key comes from `sales_date`. | A sale on a day missing from the calendar keeps its row (price NULL) instead of vanishing. |

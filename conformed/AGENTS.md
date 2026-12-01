# conformed

## Purpose
The conformed dimensions shared by every datamart: `dim_date`, `dim_store` and `dim_item`, as SQL files run by the SQL tasks of the job `conformed_dimensions` on a serverless SQL warehouse. It is not a Python module, only a data package (`__init__.py` with a docstring) so the SQL ships in the wheel and `dq_checks` can read the `CREATE` statements as package data. It reads silver tables of the sources and writes the dimensions, and it knows nothing about any mart.

## Layout
- `sql/NN_<table>.sql`: one file per dimension, numbered in run order (`01_dim_date`, `02_dim_store`, `03_dim_item`).
- `sql/99_tags.sql`: the Unity Catalog tags of the three dimensions (Databricks only, task `conformed_tags`).
- `job.yml`: the job `conformed_dimensions`. Paths in it are relative to the file. The orchestrator `stockout_radar_pipeline` runs it after the jobs (`m5`, `open_meteo`).

## Conventions
- The first statement of every file is `USE IDENTIFIER(:catalog || '.conformed');`. Other schemas are referenced by two-part names (`silver.stores`).
- Parameters are only `:catalog` and `:as_of_date`. Never put a `;` inside a string literal or comment: the local test harness splits statements on a semicolon at the end of a line.
- Dimensions are rebuilt on each run: `CREATE TABLE IF NOT EXISTS name (columns, each with COMMENT) USING DELTA COMMENT '...';` followed by `INSERT OVERWRITE name SELECT ...;`. A column change: see the RUNBOOK, "Change a table's columns"; `dq_checks` fails the run when an environment's table differs from this DDL. The `SELECT` lists columns in the DDL order.
- Every table and column has a `COMMENT`; the DDL carries its own comments.
- `99_tags.sql` sets the tags `layer`, `source` and `simulated` with `ALTER TABLE <schema>.<name> SET TAGS (...)`. A new dimension needs a line there (`tests/sql/test_tag_coverage.py` fails otherwise). It runs on Databricks only: local Spark can't run `SET TAGS`.
- `dim_date.date_key = CAST(date_format(calendar_date, 'yyyyMMdd') AS INT)`; `event_name = event_name_1`, `event_type = event_type_1`; `day_of_week = dayofweek(calendar_date)` (1 = Sunday); `is_weekend` for Saturday and Sunday.

## Must not
- Write bronze, silver, ops or mart tables.
- Hard-code a catalog name or add a parameter other than `:catalog` and `:as_of_date`.
- Use a table or column without a `COMMENT`.
- Read a mart: dimensions come from sources only.

## Tests
`tests/spark/test_gold.py` runs the dimension files on local Spark with hand-made silver rows. Local Spark does not bind named parameters (`UNBOUND_SQL_PARAMETER`, and `IDENTIFIER` rejects a concatenated parameter as not constant), so the `run_gold_sql` fixture in `tests/spark/conftest.py` replaces the `USE IDENTIFIER(...)` line and `:as_of_date` in the text; the files keep the parameters. Run the Spark tests with `make test-spark`.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Tables are created once with `CREATE TABLE IF NOT EXISTS name (cols) USING DELTA ...` and refilled each run with `INSERT OVERWRITE name SELECT ...`, not with `CREATE OR REPLACE TABLE ... (cols) ... AS SELECT`. | Measured locally (pyspark 4.2, delta-spark 4.4): a column list in a Replace Table As Select is rejected ("Schema may not be specified in a Replace Table As Select (RTAS) statement"). `INSERT OVERWRITE` replaces the rows in one Delta commit, so readers such as the app never see an empty table, and the DDL comments stay. |

# sources.m5

## Purpose
Everything for the M5 source system, from the Kaggle download to silver: the Kaggle client and the subset logic, the four bronze source definitions, the silver transforms and table specs (calendar, sales, prices, items, stores), their quality rules, the backfill reconciliation, and the tasks `ingest_m5`, `bronze_m5`, `silver_reference`, `silver_sales_daily` and `reconcile`. It knows nothing about Open-Meteo or any mart.

The source also owns its job `source_m5` (`job.yml`, paths relative to the file) and `sql/98_comments.sql` and `sql/99_tags.sql` (tasks `m5_comments`, `m5_tags`, Databricks only): comments of the four bronze tables, tags of the bronze and silver tables above, and tags of the shared ops tables `quarantine`, `dq_results`, `reconciliation` and `pipeline_runs`, which the first tasks of this job create (the first job of the run). The orchestrator `stockout_radar_pipeline` runs the job first.

## Public entry
`__init__.py` exports:
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` with `ingest_m5`, `bronze_m5`, `silver_reference`, `silver_sales_daily`, `reconcile`.
- `ingest_m5(ctx, get=requests.get, token=...) -> int`: downloads the competition zip with the token of `supply_chain_<env>` / `kaggle_api_token` and writes the subset into `landing.m5` (or `<ctx.landing_root>/m5`): the backfill, calendar and prices where the bronze streams read, the weekly feed in `_feed/week=N/`, the holdout in `_holdout/`, the zip in `raw/`. Returns the files written, 0 when the backfill files and all four `_feed` weeks exist (nothing is downloaded and the secret is not read). Also exported so cross-module Spark tests can inject a fake `get` and `token`.
- `download_competition(competition, token, target, *, scope, get, timeout_s)`, `KaggleError`: the Kaggle REST client; a 401 or 403 names the scope and key, never the token.
- `subset(sales, calendar, prices, top_n=150) -> dict[str, DataFrame]`, `read_raw(zip_path)`, `write_csv(table, path)`, `landing_path(name) -> str`: the pure-pandas subset, its reader and writer, and where each table goes under `landing.m5`. `DEPARTMENT`, `FIRST_DAY` and `LAST_DAY` are the subset's constants.
- `DECLARED`: the columns of the source's bronze and silver tables, keyed `schema.table`, read by `dq_checks` (`declared.py`).
- `SOURCES`: `dict[str, BronzeSource]` for `m5_sales_wide`, `m5_sales_feed`, `m5_calendar`, `m5_sell_prices`, in load order.
- `KEYS`, `RULES`, `TABLES`: merge keys, quality rules and silver table specs of `sales_daily`, `item_prices_weekly`, `calendar_days`, `items`, `stores`.
- `calendar_days(bronze_calendar) -> DataFrame`: typed calendar (`calendar_date`, `d_code`, `wm_yr_wk INT`, `day_name`, events, `is_snap_ca|tx|wi`).
- `sales_from_wide(bronze_wide, calendar) -> DataFrame`: unpivots the `d_*` columns, joins `calendar` (silver `calendar_days`) on `d_code`; `record_source = 'legacy_backfill'`.
- `sales_from_feed(bronze_feed) -> DataFrame`: `record_source = 'weekly_feed'`.
- `item_prices_weekly(bronze_prices, calendar) -> DataFrame`: `week_start_date` = first day of the week; `sell_price DECIMAL(10,2)`.
- `items(bronze_wide) -> DataFrame`, `stores(bronze_wide) -> DataFrame` (`weather_location_id` from the state).
- `flag_known(df, items, stores) -> DataFrame`: adds BOOLEAN `_is_known_store`, `_is_known_item` (FALSE when no match).
- `reconcile_backfill(bronze_wide, silver_sales, quarantined_backfill_cells) -> list[ReconResult]`: checks `rows_x_day_columns` and `total_units`.

## Depends on
`lakehouse.config`, `lakehouse.bronze`, `lakehouse.quality`, `lakehouse.silver`, `lakehouse.runtime`.

## Must not
- Import `sources.open_meteo`, any mart or `lakehouse.tasks`.
- Read environment variables or job parameters, or `dbutils` anywhere but `ingest.py`, where only the Kaggle token is read (DECISIONS #67) (`lakehouse.tasks` passes everything in through the `TaskContext`).
- Put the Kaggle token in a log line, an error, a job parameter or a table.
- Write gold tables.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | `week` (the `week=n` folder) is a declared string column of `m5_sales_feed`. | Spark infers it from the path as an int when the schema omits it; declaring it makes both read paths agree and keeps the replay week for audit. |
| 2026-11-28 | Columns named `_is_known_*` come from the caller; rules only reference them. | Whether a store or item is known needs the silver reference tables, which this module must not read. |
| 2026-11-28 | Silver transforms read `silver.calendar_days`, `items` and `stores` through `batch.sparkSession` and capture only table-name strings. | On serverless (Spark Connect) a transform runs on the server inside `foreachBatch`; a DataFrame or session built by the task is unusable there. |
| 2026-11-28 | `reconcile` records its checks in `ops.reconciliation` before it raises, and counts quarantined `sales_daily` rows whose JSON `record_source` is `legacy_backfill`. | The evidence of a mismatch must survive the failed run; quarantined cells are part of the legacy total. |
| 2026-11-30 | The Kaggle download is a REST call with `requests` (`Authorization: Bearer`, redirect followed by hand), not the `kaggle` package (DECISIONS #70). | The call works from serverless; the package adds a dependency (and `six`, DECISIONS #29) for one GET. Following the redirect by hand keeps the token off the storage host. |
| 2026-11-30 | `ingest_m5` is idempotent on the files, not on a watermark: it stops when the backfill files and all four `_feed` weeks exist. Files are written under a hidden `.partial` name and renamed. | A re-run of the job must not download the zip again; a half-written file is never taken for a finished one, and Auto Loader skips hidden names. |
| 2026-11-30 | The weekly feed is staged in `_feed/`, outside every stream, and `make replay` copies a week into `sales_feed/` inside the volume. | The replay needs no data on a laptop, and bronze reads a week only when it is released. |
| 2026-11-30 | Test tables for `subset` are built in code (`tests/m5_mini.py`), not committed as CSV. | A file with 762 day columns is not hand-made; the code shows exactly what each test relies on. |

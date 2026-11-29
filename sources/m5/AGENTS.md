# sources.m5

## Purpose
Everything for the M5 source system, from landing to silver: the four bronze source definitions, the silver transforms and table specs (calendar, sales, prices, items, stores), their quality rules, the backfill reconciliation, and the tasks `bronze_m5`, `silver_reference`, `silver_sales_daily` and `reconcile`. It knows nothing about Open-Meteo or any mart.

The source also owns its job `source_m5` (`job.yml`, paths relative to the file) and `sql/98_comments.sql` and `sql/99_tags.sql` (tasks `m5_comments`, `m5_tags`, Databricks only): comments of the four bronze tables, tags of the bronze and silver tables above, and tags of the shared ops tables `quarantine`, `dq_results`, `reconciliation` and `pipeline_runs`, which the first tasks of this job create (the first job of the run). The orchestrator `stockout_radar_pipeline` runs the job first.

## Public entry
`__init__.py` exports:
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` with `bronze_m5`, `silver_reference`, `silver_sales_daily`, `reconcile`.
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
- Read environment variables or job parameters (`lakehouse.tasks` passes everything in through the `TaskContext`).
- Write gold tables.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | `week` (the `week=n` folder) is a declared string column of `m5_sales_feed`. | Spark infers it from the path as an int when the schema omits it; declaring it makes both read paths agree and keeps the replay week for audit. |
| 2026-11-28 | Columns named `_is_known_*` come from the caller; rules only reference them. | Whether a store or item is known needs the silver reference tables, which this module must not read. |
| 2026-11-28 | Silver transforms read `silver.calendar_days`, `items` and `stores` through `batch.sparkSession` and capture only table-name strings. | On serverless (Spark Connect) a transform runs on the server inside `foreachBatch`; a DataFrame or session built by the task is unusable there. |
| 2026-11-28 | `reconcile` records its checks in `ops.reconciliation` before it raises, and counts quarantined `sales_daily` rows whose JSON `record_source` is `legacy_backfill`. | The evidence of a mismatch must survive the failed run; quarantined cells are part of the legacy total. |

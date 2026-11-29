# silver

## Purpose
Turns bronze rows into the typed silver tables: one transform per table, a dedupe-and-MERGE that changes only new or different rows, and an availableNow stream that runs transform → quality split → MERGE → quality record per batch. It knows nothing about gold, the simulation or how the job is wired.

## Public entry
`__init__.py` exports:
- `calendar_days(bronze_calendar) -> DataFrame`: typed calendar (`calendar_date`, `d_code`, `wm_yr_wk INT`, `day_name`, events, `is_snap_ca|tx|wi`).
- `sales_from_wide(bronze_wide, calendar) -> DataFrame`: unpivots the `d_*` columns, joins `calendar` (silver `calendar_days`) on `d_code`; `record_source = 'legacy_backfill'`.
- `sales_from_feed(bronze_feed) -> DataFrame`: `record_source = 'weekly_feed'`.
- `item_prices_weekly(bronze_prices, calendar) -> DataFrame`: `week_start_date` = first day of the week; `sell_price DECIMAL(10,2)`.
- `weather_daily(bronze_weather) -> DataFrame`: one row per day of the daily arrays; `state_id` from `WEATHER_LOCATIONS`.
- `items(bronze_wide) -> DataFrame`, `stores(bronze_wide) -> DataFrame` (`weather_location_id` from the state).
- `flag_known(df, items, stores) -> DataFrame`: adds BOOLEAN `_is_known_store`, `_is_known_item` (FALSE when no match).
- `KEYS`: key columns of the six merged tables (DESIGN §7).
- `merge(spark, target, updates, keys) -> None`: latest `_ingest_ts` per key wins; drops columns the target lacks; sets `_updated_ts`; skips rows identical to the target and skips the MERGE when none remain.
- `SilverStream(bronze_table, target_table, transform)`: frozen spec of one stream; `name` is `silver_{target_table}_from_{bronze_table}` (the checkpoint folder).
- `stream_to_silver(spark, names, stream, run_id, *, checkpoint_root=None) -> int`: availableNow stream from the bronze table into the silver table; returns the transformed rows checked (read back from `ops.dq_results`).
- `ensure_silver_tables(spark, names) -> None`: DDL with comments for the eight silver tables.

Every transform keeps `_ingest_ts`; numbers and dates are parsed with `try_cast`, so a bad value becomes NULL and is quarantined by the quality rules instead of failing the batch. Callers run `ensure_silver_tables` and `quality.ensure_ops_tables` before streaming.

## Depends on
`config`, `quality`.

## Must not
- Read environment variables or job parameters (the `tasks` module passes everything in).
- Import any module other than `config` and `quality` (not `simulation`: the `sim_` DDL copies its column list).
- Write bronze or gold tables.
- Use Python UDFs, or `collect()`/`toPandas()` on unbounded data.
- Use `cache()` or `persist()` (unsupported on serverless).
- Inside a `foreachBatch` function, use the outer `spark` session or mutate closure variables: on serverless (Spark Connect) the function runs on the server. Use `batch.sparkSession`.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | The `sim_inventory_daily` and `sim_purchase_orders` DDL copies the column names and types of `simulation.INVENTORY_SCHEMA` and `PURCHASE_ORDER_SCHEMA`; change both together. | Silver must not import `simulation`; the tables still need comments in DDL. |
| 2026-11-28 | `merge` first drops rows equal (null-safe, every column but `_updated_ts`) to the target's and skips the MERGE when none remain. | Locally (delta-spark 4.4.1) a MERGE that updates and inserts nothing still commits a new version and rewrites the matched file; an empty source commits nothing. |
| 2026-11-28 | Rows are split by the quality rules before the dedupe. | A bad row that shares a key with a good row is quarantined instead of winning or being dropped silently. |
| 2026-11-28 | `stream_to_silver` returns the sum of `rows_checked` of the table's first rule in `ops.dq_results` for the run since the call started; `quality.record` stamps rows with Spark's `current_timestamp()`. | On serverless closures don't reach the caller and `numInputRows` is None. |
| 2026-11-28 | `stream_to_silver` takes a `SilverStream(bronze_table, target_table, transform)` instead of three separate arguments. | With `checkpoint_root` the plan's signature had 7 parameters, over the ruff `max-args = 6` limit; the spec mirrors `bronze.BronzeSource` and lets the job list its streams as data. |
| 2026-11-28 | `merge` runs a SQL `MERGE INTO` over a temp view of the changed rows, not `DeltaTable.forName(...).merge`. | `delta-spark` is a dev dependency (Databricks provides it) and deptry flags an import of `delta` in `src`; SQL MERGE needs no import and is the form Databricks documents for `foreachBatch`. |
| 2026-11-29 | `stream_to_silver` returns 0 when its bronze table doesn't exist. | Measured in the first staging run: bronze skips a landing folder that doesn't exist yet (no weekly feed before the first replay), so `bronze.m5_sales_feed` is missing and `readStream.table` failed with `TABLE_OR_VIEW_NOT_FOUND`. |

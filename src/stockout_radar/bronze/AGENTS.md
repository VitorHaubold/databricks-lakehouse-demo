# bronze

## Purpose
Defines the five bronze sources (landing folder, file format, explicit schema, table) and loads new landing files into bronze Delta tables with Auto Loader. It stores values as they landed and knows nothing about typing, quality or silver.

## Public entry
`__init__.py` exports:
- `BronzeSource(table, volume, subdir, fmt, schema, partition_columns=())`: frozen dataclass for one source.
- `SOURCES`: `dict[str, BronzeSource]` for `m5_sales_wide`, `m5_sales_feed`, `m5_calendar`, `m5_sell_prices`, `open_meteo_daily`.
- `M5_SOURCES`: the four M5 source names, in load order.
- `stream_to_bronze(spark, source, names, *, autoloader=True, landing_root=None, checkpoint_root=None) -> int`: an `availableNow` stream from the landing folder into `bronze.<table>`; returns the rows read (0 when nothing is new). When the landing folder doesn't exist yet, it creates the empty table (the stream's columns) and returns 0. `autoloader=False`, `landing_root` and `checkpoint_root` exist for local tests only.

## Depends on
`config`.

## Must not
- Transform values, dedupe or read silver. Bronze keeps what landed, plus `_ingest_ts`, `_source_file` and `_rescued_data`.
- Use `processingTime` triggers; every run is `availableNow`.
- Hard-code paths or table names; they come from `config.Names`.
- Read environment variables or job parameters (the `tasks` module passes everything in).

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | `week` (the `week=n` folder) is a declared string column of `m5_sales_feed`. | Spark infers it from the path as an int when the schema omits it; declaring it makes both read paths agree and keeps the replay week for audit. |
| 2026-11-28 | Local mode (`autoloader=False`) reads with the plain file source and adds `_rescued_data` as NULL. | Auto Loader needs Databricks; tests still see the same bronze columns. |
| 2026-11-29 | A missing landing folder creates the empty bronze table instead of skipping it. | Measured in the first staging and prod runs: with no weekly feed replayed, `bronze.m5_sales_feed` didn't exist and `gold_comments` failed with `TABLE_OR_VIEW_NOT_FOUND` (so `gold_tags` was skipped). The empty table has the stream's columns and no partitioning, like the table Auto Loader creates, so later files append to it. |

# lakehouse.bronze

## Purpose
The generic Auto Loader engine: loads new landing files of one `BronzeSource` into a bronze Delta table. It stores values as they landed and knows nothing about which sources exist (they live in `sources/<system>/`), nor about typing, quality or silver.

## Public entry
`__init__.py` exports:
- `BronzeSource(table, volume, subdir, fmt, schema, partition_columns=(), path_column=None)`: frozen dataclass for one source. `path_column` is an optional `(column, regex)`: a string column filled with the regex's first group matched against each row's file path.
- `stream_to_bronze(spark, source, names, *, autoloader=True, landing_root=None, checkpoint_root=None) -> int`: an `availableNow` stream from the landing folder into `bronze.<table>`; returns the rows read (0 when nothing is new). When the landing folder doesn't exist yet, it creates the empty table (the stream's columns) and returns 0. `autoloader=False`, `landing_root` and `checkpoint_root` exist for local tests only.

- `declared_bronze(sources) -> dict[str, dict[str, str]]`: the columns (name to Spark type) of each bronze table, keyed `bronze.<table>`: the source schema, then `_rescued_data`, `_ingest_ts`, `_source_file` and the path column. The empty-table path uses the same list.

## Depends on
`lakehouse.config`.

## Must not
- Transform values, dedupe or read silver. Bronze keeps what landed, plus `_ingest_ts`, `_source_file` and `_rescued_data`.
- Use `processingTime` triggers; every run is `availableNow`.
- Hard-code paths or table names; they come from `config.Names`.
- Read environment variables or job parameters (the sources' tasks pass everything in).
- Know a concrete source: no table, volume or column names of M5 or Open-Meteo.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Local mode (`autoloader=False`) reads with the plain file source and adds `_rescued_data` as NULL. | Auto Loader needs Databricks; tests still see the same bronze columns. |
| 2026-11-29 | A missing landing folder creates the empty bronze table instead of skipping it. | Measured in the first staging and prod runs: with no weekly feed replayed, `bronze.m5_sales_feed` didn't exist and `gold_comments` failed with `TABLE_OR_VIEW_NOT_FOUND` (so `gold_tags` was skipped). The empty table has the stream's columns and no partitioning, like the table Auto Loader creates, so later files append to it. |

# quality

## Purpose
Declares the data quality rules as data, splits a DataFrame into valid and quarantined rows, reconciles the legacy backfill against silver, and judges a finished run. It knows nothing about how silver is merged or how gold is built.

## Public entry
`__init__.py` exports:
- `Rule(name, expr)`: frozen dataclass; `expr` is a Spark SQL boolean that is TRUE for a valid row (NULL counts as a failure).
- `RULES`: `dict[str, tuple[Rule, ...]]` for `sales_daily`, `item_prices_weekly`, `calendar_days`, `weather_daily`, `items`, `stores`.
- `RuleResult(table_name, rule_name, rows_checked, rows_failed)`: frozen dataclass with property `passed`.
- `split(df, table_name, run_id) -> (valid, quarantined, results)`: valid rows keep the input columns; a bad row is quarantined once, under the first failing rule in `RULES` order; per-rule counts come from one aggregation and count every rule a row fails. Raises `KeyError` for a table without rules.
- `record(spark, names, quarantined, results, run_id) -> None`: appends to `ops.quarantine` and `ops.dq_results`.
- `ReconResult(check_name, legacy_value, lakehouse_value)`: frozen dataclass with property `matches`.
- `reconcile_backfill(bronze_wide, silver_sales, quarantined_backfill_cells) -> list[ReconResult]`: checks `rows_x_day_columns` and `total_units`.
- `record_reconciliation(spark, names, results, run_id) -> None`: appends to `ops.reconciliation`.
- `evaluate_run(results, latest_sales_date, latest_risk_as_of, risk_rows_latest, series_count) -> list[str]`: failure messages (`rule failed`, `stale gold`, `row count`); empty when all is fine.
- `ensure_ops_tables(spark, names) -> None`: creates the three ops tables with comments.

## Depends on
`config`.

## Must not
- Read environment variables or job parameters (the `tasks` module passes everything in).
- Import any module other than `config`.
- Read or write silver or gold tables; it only receives DataFrames and writes the `ops` tables above.
- Use Python UDFs or `collect()` unbounded data; only small aggregates are collected.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Columns named `_is_known_*` come from the caller; rules only reference them. | Whether a store or item is known needs the silver reference tables, which this module must not read. |
| 2026-11-28 | A quarantined row carries only its first failing rule, while `rows_failed` counts every failing rule. | One row is stored once, yet the results still show each rule's full effect. |

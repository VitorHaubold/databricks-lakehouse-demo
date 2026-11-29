# lakehouse.quality

## Purpose
The generic rule engine: splits a DataFrame into valid and quarantined rows by declared rules, records the results in the `ops` tables, and judges a finished run. The concrete rules per table belong to the source that owns the table. It knows nothing about how silver is merged or how gold is built.

## Public entry
`__init__.py` exports:
- `Rule(name, expr)`: frozen dataclass; `expr` is a Spark SQL boolean that is TRUE for a valid row (NULL counts as a failure).
- `RuleResult(table_name, rule_name, rows_checked, rows_failed)`: frozen dataclass with property `passed`.
- `split(df, table_name, rules, run_id) -> (valid, quarantined, results)`: valid rows keep the input columns; a bad row is quarantined once, under the first failing rule in `rules` order; per-rule counts come from one aggregation and count every rule a row fails. Raises `ValueError` when `rules` is empty.
- `record(spark, names, quarantined, results, run_id) -> None`: appends to `ops.quarantine` and `ops.dq_results`.
- `ReconResult(check_name, legacy_value, lakehouse_value)`: frozen dataclass with property `matches`.
- `record_reconciliation(spark, names, results, run_id) -> None`: appends to `ops.reconciliation`.
- `evaluate_run(results, latest_sales_date, latest_risk_as_of, risk_rows_latest, series_count) -> list[str]`: failure messages (`rule failed`, `stale gold`, `row count`); empty when all is fine.
- `ensure_ops_tables(spark, names) -> None`: creates the three ops tables with comments.

## Depends on
`lakehouse.config`.

## Must not
- Read environment variables or job parameters (the sources' tasks pass everything in).
- Import any module other than `config`.
- Know a concrete table or rule set: rules are passed in.
- Read or write silver or gold tables; it only receives DataFrames and writes the `ops` tables above.
- Use Python UDFs or `collect()` unbounded data; only small aggregates are collected.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | A quarantined row carries only its first failing rule, while `rows_failed` counts every failing rule. | One row is stored once, yet the results still show each rule's full effect. |

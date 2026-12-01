# lakehouse.quality

## Purpose
The generic rule engine: splits a DataFrame into valid and quarantined rows by declared rules, records the results in the `ops` tables, and judges a finished run. The concrete rules per table belong to the source that owns the table. It knows nothing about how silver is merged or how gold is built.

## Public entry
`__init__.py` exports:
- `Rule(name, expr)`: frozen dataclass; `expr` is a Spark SQL boolean that is TRUE for a valid row (NULL counts as a failure).
- `RuleResult(table_name, rule_name, rows_checked, rows_failed)`: frozen dataclass with property `passed`.
- `split(df, table_name, rules, run_id) -> (valid, quarantined, results)`: valid rows keep the input columns; a bad row is quarantined once, under the first failing rule in `rules` order; per-rule counts come from one aggregation and count every rule a row fails. Raises `ValueError` when `rules` is empty.
- `record(spark, names, quarantined, results, run_id) -> None`: appends to `ops.quarantine` and `ops.dq_results`.
- `check(spark, catalog, table, df, rules, run_id) -> DataFrame`: the one call for a job notebook. `table` is `schema.table`, `rules` maps a rule name to a SQL boolean; it creates the ops tables, runs `split` (under the bare table name, as the silver engine does), calls `record` and returns the valid rows. Raises `ValueError` when `rules` is empty.
- `ReconResult(check_name, legacy_value, lakehouse_value)`: frozen dataclass with property `matches`.
- `record_reconciliation(spark, names, results, run_id) -> None`: appends to `ops.reconciliation`.
- `evaluate_run(results, latest_sales_date, latest_risk_as_of, risk_rows_latest, series_count) -> list[str]`: failure messages (`rule failed`, `stale gold`, `row count`); empty when all is fine.
- `ensure_ops_tables(spark, names) -> None`: creates the three ops tables with comments.
- `Declared`: `dict[str, dict[str, str]]`, the columns (name to Spark type) of each table, keyed `schema.table`.
- `parse_create_tables(sql) -> Declared`: the columns of every `CREATE TABLE IF NOT EXISTS name (...)` in the text; a bare name takes its schema from the `USE IDENTIFIER(:catalog || '.schema')` line. It reads the column lines this repo writes (`name TYPE [NOT NULL] [COMMENT '...']`, then `USING DELTA`, `CLUSTER BY`, `COMMENT`), including comments with commas, parentheses and quotes.
- `declared_from_specs(schema, specs) -> Declared`: the same for silver-style specs (table name to `(comment, column definitions)`); `declared_from_package(package) -> Declared`: the tables created by the `sql/*.sql` files and `notebooks/*.ipynb` (their `target = f"{catalog}.<schema>.<table>"` line) of a package, read as package data; either folder may be missing; a notebook names each table it creates in any `<var> = f"{catalog}.<schema>.<table>"` line, and a CREATE through a variable not set that way raises `ValueError`; `declared_from_job_folder(package, folder) -> Declared`: the same for the `*.sql` and `*.ipynb` steps at the root of a `jobs/<name>/` folder; `ops_declared() -> Declared`: the three ops tables.
- `normalize_type(text) -> str`: a SQL type in Spark's `simpleString` form (`INTEGER` is `int`, `DECIMAL` is `decimal(10,0)`).
- `schema_messages(label, expected, actual, strict=False) -> list[str]`: one message per difference, `<label> <schema>.<table>: column X missing`, `... : X is int, declared string` (`expected` when not strict), `... : unexpected column Y` (strict only) or `... : table missing`.
- `check_schemas(spark, names, declared, contract) -> list[str]`: reads each table's columns with `spark.table(...).schema` and returns the `schema drift` messages (strict, for `declared`) and the `contract` messages (a contract lists only the columns a consumer relies on, so extra columns are fine). Undeclared tables are ignored.

## Depends on
`lakehouse.config`.

## Must not
- Read environment variables or job parameters (the sources' tasks pass everything in).
- Import any module other than `config`.
- Know a concrete table or rule set: rules, declared schemas and contracts are passed in.
- Read or write silver or gold tables; it only receives DataFrames and writes the `ops` tables above.
- Use Python UDFs or `collect()` unbounded data; only small aggregates are collected.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | The declared schema is parsed from the `CREATE` statements the job already runs; there are no schema files. Types are compared in Spark's `simpleString` form; column order and comments are not checked. | One source of truth. A comparison of names and types catches the drift that breaks readers; order and comments change nothing for them. |
| 2026-11-28 | A quarantined row carries only its first failing rule, while `rows_failed` counts every failing rule. | One row is stored once, yet the results still show each rule's full effect. |

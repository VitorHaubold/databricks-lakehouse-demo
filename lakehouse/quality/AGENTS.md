# lakehouse.quality

## Purpose
The generic rule engine: splits a DataFrame into valid and quarantined rows by declared rules, records the results in the `ops` tables, and checks table schemas against what the jobs declare. The concrete rules per table belong to the source that owns the table. It knows nothing about how silver is written or how gold is built.

## Public entry
`__init__.py` exports the names below. The names that need `pyspark` (`Rule`, `RuleResult`, `split`, `record`, `check`, `ensure_ops_tables`, `ops_declared`, `record_reconciliation`, `check_schemas`, `schema_messages`) load on first use (a module-level `__getattr__`), so `from lakehouse.quality import X` works as always while importing the package, `Declared`, `ReconResult`, the CREATE parsing and `normalize_type` needs no Spark: `lakehouse.validate` and the context server run on a laptop without it.
- `Rule(name, expr)`: frozen dataclass; `expr` is a Spark SQL boolean that is TRUE for a valid row (NULL counts as a failure).
- `RuleResult(table_name, rule_name, rows_checked, rows_failed)`: frozen dataclass with property `passed`.
- `split(df, table_name, rules, run_id) -> (valid, quarantined, results)`: valid rows keep the input columns; a bad row is quarantined once, under the first failing rule in `rules` order; per-rule counts come from one aggregation and count every rule a row fails. Raises `ValueError` when `rules` is empty.
- `record(spark, names, quarantined, results, run_id) -> None`: appends to `ops.quarantine` and `ops.dq_results`.
- `check(spark, ops, table, df, rules, run_id) -> DataFrame`: the one call for a job notebook. `table` is `schema.table`, `rules` maps a rule name to a SQL boolean; it creates the ops tables, runs `split` (under the bare table name, as the jobs do), calls `record` and returns the valid rows. Raises `ValueError` when `rules` is empty.
- `ReconResult(check_name, legacy_value, lakehouse_value)`: frozen dataclass with property `matches`.
- `record_reconciliation(spark, names, results, run_id) -> None`: appends to `ops.reconciliation`.
- `ensure_ops_tables(spark, names) -> None`: creates the ops tables with comments: `quarantine`, `dq_results`, `reconciliation`, and `context_nodes`, `context_edges`, `context_rules` and `context_calls` (written by `lakehouse.context`: the first three by the task, `context_calls` by the App's call log; declared here so `dq_checks` drift-checks them).
- `Declared`: `dict[str, dict[str, str]]`, the columns (name to Spark type) of each table, keyed by table id (`silver.t`, `ops.t`, `gold.<job>.t`).
- `parse_create_tables(sql) -> Declared`: the columns of every `CREATE TABLE IF NOT EXISTS name (...)` in the text, keyed by the name as written (the platform's own `ops.<table>` DDL). It reads the column lines this repo writes (`name TYPE [NOT NULL] [COMMENT '...']`, then `USING DELTA`, `CLUSTER BY`, `COMMENT`), including comments with commas, parentheses and quotes.
- `declared_from_steps(job, steps) -> Declared`: the tables created by the step files of job `job`, given as `{file name: text}`, keyed by table id (`lakehouse.config.table_id`). A SQL step names a table `IDENTIFIER(:<param> || '.<table>')` or bare after `USE IDENTIFIER(:<param>)`; a notebook in any `<var> = f"{<param>}.<table>"` line (or inline as `{<param>}.<table>`). Any other name, or a parameter that is not a table namespace, raises `ValueError` naming the file (`jobs/<job>/<file>`). `lakehouse.validate` uses it per file. `declared_from_job_folder(folder) -> Declared`: the same over the `*.sql` and `*.ipynb` steps at the root of a job folder, the job being the folder's name; `ops_declared() -> Declared`: the three ops tables.
- `normalize_type(text) -> str`: a SQL type in Spark's `simpleString` form (`INTEGER` is `int`, `DECIMAL` is `decimal(10,0)`).
- `schema_messages(label, expected, actual, strict=False) -> list[str]`: one message per difference, `<label> <schema>.<table>: column X missing`, `... : X is int, declared string` (`expected` when not strict), `... : unexpected column Y` (strict only) or `... : table missing`.
- `check_schemas(spark, resolve, declared, contract) -> list[str]`: reads each table's columns with `spark.table(...).schema` and returns the `schema drift` messages (strict, for `declared`) and the `contract` messages (a contract lists only the columns a consumer relies on, so extra columns are fine). Undeclared tables are ignored.

## Depends on
`lakehouse.config`.

## Must not
- Import a Spark-dependent submodule at the top of `__init__.py`: add it to the lazy names instead (import-linter checks that `lakehouse.validate` and `lakehouse.context` never reach `pyspark`).
- Read environment variables or job parameters (the sources' tasks pass everything in).
- Import any module other than `config`.
- Know a concrete table or rule set: rules, declared schemas and contracts are passed in.
- Read or write silver or gold tables; it only receives DataFrames and writes the `ops` tables above.
- Use Python UDFs or `collect()` unbounded data; only small aggregates are collected.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-12-01 | The Spark-dependent names of `__init__.py` load lazily (PEP 562). | The validator and the context server must import without `pyspark`; import-linter sees only static imports, so it can then forbid the path. |
| 2026-11-29 | The declared schema is parsed from the `CREATE` statements the job already runs; there are no schema files. Types are compared in Spark's `simpleString` form; column order and comments are not checked. | One source of truth. A comparison of names and types catches the drift that breaks readers; order and comments change nothing for them. |
| 2026-11-28 | A quarantined row carries only its first failing rule, while `rows_failed` counts every failing rule. | One row is stored once, yet the results still show each rule's full effect. |

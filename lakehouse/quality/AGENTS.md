# lakehouse.quality

## Purpose
The generic rule engine: splits a DataFrame into valid and quarantined rows by declared rules, records results in the `ops` tables, parses the CREATE statements the jobs declare and checks table schemas against them. The concrete rules belong to the job that owns the table.

## Public entry
`__init__.py` exports (the Spark-dependent names load lazily through a module-level `__getattr__`, so `lakehouse.validate` and the context server import without `pyspark`):
- `check(spark, ops, table, df, rules, run_id) -> DataFrame`: the one call for a job notebook. `rules` maps a rule name to a SQL boolean (TRUE means valid, NULL counts as a failure); it creates the ops tables, splits, records and returns the valid rows. `ValueError` when `rules` is empty.
- `Rule`, `RuleResult`, `split(df, table_name, rules, run_id)`, `record(...)`: the pieces of `check`. A bad row is quarantined once, under its first failing rule; `rows_failed` counts every failing rule.
- `ReconResult`, `record_reconciliation(...)`: append to `ops.reconciliation`.
- `ensure_ops_tables(spark, names)` and `ops_declared()`: the ops tables (`quarantine`, `dq_results`, `reconciliation`, `context_nodes`, `context_edges`, `context_rules`) and their declared columns.
- `Declared`, `parse_create_tables(sql)`, `declared_from_steps(job, steps)`, `declared_from_job_folder(folder)`: the columns of the tables a job's steps create, keyed by table id; a table name that is not built from a namespace parameter raises `ValueError` naming the file.
- `normalize_type(text)`, `schema_messages(...)`, `check_schemas(spark, resolve, declared, contract)`: the schema-drift and contract messages. Declared tables are compared strictly; a contract lists only the columns a consumer relies on.

## Depends on
`lakehouse.config`.

## Must not
- Import a Spark-dependent submodule at the top of `__init__.py`; add it to the lazy names.
- Read environment variables or job parameters; everything is passed in.
- Import any module other than `config`, or `pandas` or `requests`.
- Know a concrete table or rule set, or read or write silver or gold tables; it writes only the `ops` tables.
- Use Python UDFs or `collect()` unbounded data.

## Testing
`uv run pytest lakehouse/quality -q`.

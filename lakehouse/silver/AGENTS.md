# lakehouse.silver

## Purpose
The DDL loop for silver table specs, still used by `datamarts.stockout_risk`. The jobs under `jobs/` create and write their own bronze and silver tables in their notebooks; the generic bronze and silver engines (stream, merge) were deleted (DECISIONS #81). This module goes when the mart is converted to a job.

## Public entry
`__init__.py` exports:
- `ensure_silver_tables(spark, names, tables) -> None`: DDL with comments for the given table specs (`TableSpecs`: table name to `(table comment, column definitions)`).
- `TableSpecs`: the type of those specs.

## Depends on
`lakehouse.config`.

## Must not
- Read environment variables or job parameters.
- Import any module other than `config`.
- Know a concrete table: no table names, keys or rules of any source or mart.
- Write bronze or gold tables.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-30 | The stream, merge and `UPDATED_TS` were deleted; only the DDL loop stays. | Every job writes its tables itself; only the mart still called the DDL loop (DECISIONS #81). |

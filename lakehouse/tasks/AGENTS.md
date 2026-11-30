# lakehouse.tasks

## Purpose
The job's command line: parses the arguments, builds the `TaskContext` and runs one task. It holds the `TASKS` registry, merged from the `TASKS` dict that each source and mart exports, and the `DECLARED` schema of every table, merged from what each package declares. It is the only place that reads command-line arguments or environment variables, and the only one that uses `dbutils`, except that a source's task code reads its own API key from its secret scope (root AGENTS.md, DECISIONS #67). It holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id`, `--as-of-date` are optional. `--landing-root`, `--checkpoint-root` and `--no-autoloader` are for local tests only. Returns 0; a failed task raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of job task names (`ingest_weather`, `ingest_m5`, `bronze_m5`, `bronze_weather`, `silver_reference`, `silver_sales_daily`, `silver_weather_daily`, `simulate_inventory`, `reconcile`, `dq_checks`). Task functions raise on any failure. `dq_checks` is `stockout_risk.dq_checks` bound to `DECLARED` and `stockout_risk.CONTRACT`.
- `DECLARED`: `dict[str, dict[str, str]]`, the columns of every table the pipeline creates, keyed `schema.table`: `quality.ops_declared()`, `ops.pipeline_runs` (from `runtime.CREATE_RUNS`), `m5.DECLARED`, `open_meteo.DECLARED`, the `conformed/sql` files and `stockout_risk.DECLARED`.

## Depends on
`lakehouse.config`, `lakehouse.runtime`, and the `__init__.py` of every source and mart (`sources.m5`, `sources.open_meteo`, `datamarts.stockout_risk`).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their source or mart.
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | `dq_checks` is registered here as a `functools.partial` with the merged declarations and the mart's contract. | Only `tasks` sees every package, and no engine or source may import another, so the drift check gets its input here. |
| 2026-11-29 | A new source or mart adds its tasks by exporting a `TASKS` dict; `cli.py` merges the dicts. | The registry stays the only place that knows every package, without any package knowing another. |

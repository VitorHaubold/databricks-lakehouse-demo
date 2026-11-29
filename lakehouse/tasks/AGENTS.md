# lakehouse.tasks

## Purpose
The job's command line: parses the arguments, builds the `TaskContext` and runs one task. It holds the `TASKS` registry, merged from the `TASKS` dict that each source and mart exports. It is the only place that reads command-line arguments, `dbutils` or environment variables. It holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id`, `--as-of-date` are optional. `--landing-root`, `--checkpoint-root` and `--no-autoloader` are for local tests only. Returns 0; a failed task raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of job task names (`ingest_weather`, `bronze_m5`, `bronze_weather`, `silver_reference`, `silver_sales_daily`, `silver_weather_daily`, `simulate_inventory`, `reconcile`, `dq_checks`). Task functions raise on any failure.

## Depends on
`lakehouse.config`, `lakehouse.runtime`, and the `__init__.py` of every source and mart (`sources.m5`, `sources.open_meteo`, `datamarts.stockout_risk`).

## Must not
- Hold business logic: window arithmetic, schemas, rules and task bodies live in their source or mart.
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-29 | A new source or mart adds its tasks by exporting a `TASKS` dict; `cli.py` merges the dicts. | The registry stays the only place that knows every package, without any package knowing another. |

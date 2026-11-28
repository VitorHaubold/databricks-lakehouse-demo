# tasks

## Purpose
Job entry points: wires the other modules into the tasks of the `stockout_radar_pipeline` job and records every run in `ops.pipeline_runs`. It is the only place that reads command-line arguments, `dbutils` or environment variables. It holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id`, `--as-of-date` are optional. `--landing-root`, `--checkpoint-root` and `--no-autoloader` are for local tests only. Returns 0; a failed task raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of job task names (`ingest_weather`, `bronze_m5`, `bronze_weather`). Task functions raise on any failure.
- `TaskContext`, `ingest_weather(ctx, get=requests.get)`: exported so cross-module Spark tests can build a context and inject a fake HTTP `get`.

## Depends on
Any module's `__init__.py`.

## Must not
- Hold business logic beyond wiring and I/O (window arithmetic, schemas and rules live in their modules).
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Every task runs inside `tracked`, which writes the `pipeline_runs` row (success or failed) and re-raises. `main` records a failure only if `tracked` did not. | One row per execution, and a failure still fails the job. |
| 2026-11-28 | `ingest_weather` writes landing files with plain file I/O and moves the watermark after each file. | Volumes are FUSE-mounted, so no `dbutils` is needed; a later failure keeps earlier progress. |

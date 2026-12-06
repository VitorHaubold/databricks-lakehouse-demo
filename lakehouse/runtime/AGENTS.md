# lakehouse.runtime

## Purpose
What every job task shares: the `TaskContext` built once by the CLI, and the run bookkeeping that writes `ops.pipeline_runs`. `dq_checks` and the job notebooks (`log_run`) use it. It holds no business logic.

## Public entry
`__init__.py` exports:
- `TaskContext`: frozen dataclass with `spark`, `names` (the `ops.<domain>` namespace), `env`, `domain`, `run_id`.
- `tracked(ctx, task_name, body) -> int`: runs `body`, records success or failure in `ops.pipeline_runs`, re-raises a failure.
- `record_run(ctx, task_name, rows_in, rows_out, status, started_ts)`: appends one row and publishes `rows_out` as a job task value on Databricks.
- `log_run(spark, ops, run_id, task, rows_out, started_ts)`: a success row for a notebook step, without a `TaskContext`; `ops` is the job's `ops` parameter.
- `CREATE_RUNS`: the DDL template of `ops.pipeline_runs`, so `lakehouse.tasks` can declare its columns.
- `was_recorded(error) -> bool`: True when `tracked` already wrote the failed run for this error.

## Depends on
`lakehouse.config`.

## Must not
- Read command-line arguments or environment variables other than `DATABRICKS_RUNTIME_VERSION` (`lakehouse.tasks` builds the context).
- Swallow exceptions: a failed task must raise, because `python_wheel_task` ignores return values.
- Import `lakehouse.quality`, any job or any other module.

## Decisions
- Every task runs inside `tracked`, which writes the `pipeline_runs` row (success or failed) and re-raises; `main` records a failure only if `tracked` did not — one row per execution, and a failure still fails the job.

## Testing
`uv run pytest lakehouse/runtime -q`.

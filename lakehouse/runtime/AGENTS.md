# lakehouse.runtime

## Purpose
What every job task shares: the `TaskContext` built once by the CLI, and the run bookkeeping (`tracked`, `record_run`, `was_recorded`) that writes `ops.pipeline_runs`. `dq_checks` and the job notebooks (`log_run`) import it. It holds no business logic and reads no command-line arguments, `dbutils` aside (the `rows_out` task value).

## Public entry
`__init__.py` exports:
- `TaskContext`: frozen dataclass with `spark`, `names` (the `ops.<domain>` namespace), `env`, `domain` and `run_id`.
- `tracked(ctx, task_name, body) -> int`: runs `body`, records the run as success or failed in `ops.pipeline_runs`, and re-raises a failure.
- `record_run(ctx, task_name, rows_in, rows_out, status, started_ts) -> None`: appends one `pipeline_runs` row and publishes `rows_out` as a job task value on Databricks.
- `log_run(spark, ops, run_id, task, rows_out, started_ts) -> None`: a success row for a job notebook step, without a `TaskContext`; `ops` is the job's `ops` parameter (`<catalog>.<schema>`) and `env` is the catalog's prefix and `rows_in` equals `rows_out`. It and `record_run` share one writer.
- `CREATE_RUNS`: the DDL template (`{table}`) of `ops.pipeline_runs`, exported so `lakehouse.tasks` can declare its columns.
- `was_recorded(error) -> bool`: True when `tracked` already wrote the failed run for this error.

## Depends on
`lakehouse.config`.

## Must not
- Read command-line arguments or environment variables other than `DATABRICKS_RUNTIME_VERSION` (`lakehouse.tasks` builds the context).
- Swallow exceptions: a failed task must raise, because `python_wheel_task` ignores return values.
- Import any job or other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Every task runs inside `tracked`, which writes the `pipeline_runs` row (success or failed) and re-raises. `main` records a failure only if `tracked` did not. | One row per execution, and a failure still fails the job. |

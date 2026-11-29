# tasks

## Purpose
Job entry points: wires the other modules into the tasks of the `stockout_radar_pipeline` job and records every run in `ops.pipeline_runs`. It is the only place that reads command-line arguments, `dbutils` or environment variables. It holds no business logic.

## Public entry
`__init__.py` exports:
- `main(argv=None) -> int`: the `stockout-radar-task` command. `--task`, `--env` are required; `--catalog` defaults to `catalog_for(env)`; `--run-id`, `--as-of-date` are optional. `--landing-root`, `--checkpoint-root` and `--no-autoloader` are for local tests only. Returns 0; a failed task raises.
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` of job task names (`ingest_weather`, `bronze_m5`, `bronze_weather`, `silver_reference`, `silver_sales_daily`, `silver_weather_daily`, `simulate_inventory`, `reconcile`, `dq_checks`). Task functions raise on any failure.
- `TaskContext`, `ingest_weather(ctx, get=requests.get)`: exported so cross-module Spark tests can build a context and inject a fake HTTP `get`.

## Depends on
Any module's `__init__.py`; today `config`, `ingest`, `bronze`, `quality`, `silver` and `simulation`.

## Must not
- Hold business logic beyond wiring and I/O (window arithmetic, schemas and rules live in their modules).
- Swallow exceptions or return an error code: `python_wheel_task` ignores return values, so a failed task must raise.
- Be imported by any other module.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Every task runs inside `tracked`, which writes the `pipeline_runs` row (success or failed) and re-raises. `main` records a failure only if `tracked` did not. | One row per execution, and a failure still fails the job. |
| 2026-11-28 | `ingest_weather` writes landing files with plain file I/O and moves the watermark after each file. | Volumes are FUSE-mounted, so no `dbutils` is needed; a later failure keeps earlier progress. |
| 2026-11-28 | Silver transforms read `silver.calendar_days`, `items` and `stores` through `batch.sparkSession` and capture only table-name strings. | On serverless (Spark Connect) a transform runs on the server inside `foreachBatch`; a DataFrame or session built by the task is unusable there. |
| 2026-11-28 | `simulate_inventory` first builds every series on every day from the global first to the global last sales date, with `units_sold = 0` for missing days. | The pure simulation rejects date gaps, and a quarantined sales row leaves one; a missing day counts as no demand. |
| 2026-11-28 | `simulate_inventory` writes nothing (returns 0) when both sim tables have rows and the last Delta commit of `sim_inventory_daily` is not older than `max(_updated_ts)` of `silver.sales_daily`. A change to the simulation code alone does not re-simulate: empty the two sim tables first. | A re-run of the job must add no Delta version; the full overwrite is the only write of these tables. |
| 2026-11-28 | `reconcile` records its checks in `ops.reconciliation` before it raises, and counts quarantined `sales_daily` rows whose JSON `record_source` is `legacy_backfill`. | The evidence of a mismatch must survive the failed run; quarantined cells are part of the legacy total. |
| 2026-11-28 | `dq_checks` runs last with `run_if: ALL_DONE`. It reads the `ops.dq_results` rows of its own `run_id`, the latest as-of day of `gold.fact_stockout_risk` and its row count, and the series count of silver sales; `quality.evaluate_run` turns them into messages and the task raises one `RuntimeError` joining them. The expected sales day is `--as-of-date` (the job passes its `as_of_date` parameter) or, when empty, `max(sales_date)`. | A failed rule, stale gold or a wrong row count must fail the run, even when an earlier task failed; a re-run with no new rows records no rules and checks only the gold counts. |

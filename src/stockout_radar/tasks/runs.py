import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime

from stockout_radar.tasks.context import TaskContext

log = logging.getLogger(__name__)

RUN_COLUMNS = (
    "run_id STRING, task_name STRING, env STRING, rows_in BIGINT, rows_out BIGINT, "
    "status STRING, started_ts TIMESTAMP, finished_ts TIMESTAMP"
)
CREATE_RUNS = """
CREATE TABLE IF NOT EXISTS {table} (
    run_id STRING COMMENT 'Job run id, or "local" outside a job',
    task_name STRING COMMENT 'Job task name (the --task value)',
    env STRING COMMENT 'dev, staging or prod',
    rows_in BIGINT COMMENT 'Rows (or files, for ingest tasks) the task read',
    rows_out BIGINT COMMENT 'Rows (or files, for ingest tasks) the task wrote',
    status STRING COMMENT 'success or failed',
    started_ts TIMESTAMP COMMENT 'When the task started',
    finished_ts TIMESTAMP COMMENT 'When the task finished'
) USING DELTA
COMMENT 'One row per task execution: counts, status and timings'
"""


def record_run(
    ctx: TaskContext,
    task_name: str,
    rows_in: int,
    rows_out: int,
    status: str,
    started_ts: datetime,
) -> None:
    """Append one row to `ops.pipeline_runs` and publish `rows_out` as a job task value."""
    table = ctx.names.table("ops", "pipeline_runs")
    ctx.spark.sql(CREATE_RUNS.format(table=table))
    row = (
        ctx.run_id,
        task_name,
        ctx.env,
        rows_in,
        rows_out,
        status,
        started_ts,
        datetime.now(UTC),
    )
    ctx.spark.createDataFrame([row], RUN_COLUMNS).write.format("delta").mode("append").saveAsTable(
        table
    )
    if os.environ.get("DATABRICKS_RUNTIME_VERSION"):
        # Only exists on Databricks, so it is imported here.
        from databricks.sdk.runtime import dbutils  # noqa: PLC0415

        dbutils.jobs.taskValues.set("rows_out", rows_out)


def was_recorded(error: BaseException) -> bool:
    """True when `tracked` already wrote the failed run for this error."""
    return getattr(error, "run_recorded", False)


def tracked(ctx: TaskContext, task_name: str, body: Callable[[], int]) -> int:
    """Run `body`, which returns a row count, and record the run as success or failed.

    A failure is recorded when possible and the original error is raised again, so the job
    task fails. The count is stored as both rows_in and rows_out.
    """
    started = datetime.now(UTC)
    try:
        rows = body()
    except Exception as error:
        try:
            record_run(ctx, task_name, 0, 0, "failed", started)
            error.run_recorded = True
        except Exception:
            log.exception("Could not record the failed run of %s", task_name)
        raise
    record_run(ctx, task_name, rows, rows, "success", started)
    return rows

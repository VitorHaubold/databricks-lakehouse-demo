import argparse
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

from pyspark.sql import SparkSession

from lakehouse.config import ENVIRONMENTS, Names, catalog_for
from lakehouse.context.task import context_graph
from lakehouse.quality import Declared, ops_declared, parse_create_tables
from lakehouse.runtime import CREATE_RUNS, TaskContext, record_run, was_recorded
from lakehouse.tasks.discovery import discover
from lakehouse.tasks.dq import dq_checks
from lakehouse.validate import read_job_files

log = logging.getLogger(__name__)

# Every job folder found on disk, merged: nothing here names a job.
_FOUND = discover(
    base={**ops_declared(), **parse_create_tables(CREATE_RUNS.format(table="ops.pipeline_runs"))}
)

# The columns every table of the pipeline must have.
DECLARED: Declared = _FOUND.declared
# The owner of every declared table: `jobs.<name>` or `the platform`.
DECLARED_BY: dict[str, str] = _FOUND.declared_by


def _context_graph(ctx: TaskContext) -> int:
    """Write the graph of the job folders in the wheel; the wheel's version is `min_version`."""
    jobs = Path(import_module("jobs").__path__[0])
    return context_graph(ctx, read_job_files(jobs), version("stockout-radar"))


# What the wheel tasks of the orchestrator can run.
TASKS: dict[str, Callable[[TaskContext], int]] = {
    "dq_checks": partial(dq_checks, declared=DECLARED, contract=_FOUND.contract),
    "context_graph": _context_graph,
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stockout-radar-task")
    parser.add_argument("--task", required=True, choices=sorted(TASKS))
    parser.add_argument("--env", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--catalog", help="Defaults to the catalog of --env")
    parser.add_argument("--run-id", default="local")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one wheel task. A failure is recorded in `ops.pipeline_runs` and raised again.

    `python_wheel_task` ignores return values, so a failed task must raise to fail the job.
    """
    logging.basicConfig(level=logging.INFO)
    args = _parser().parse_args(argv)
    ctx = TaskContext(
        spark=SparkSession.builder.getOrCreate(),
        names=Names(args.catalog or catalog_for(args.env)),
        env=args.env,
        run_id=args.run_id,
    )
    started = datetime.now(UTC)
    try:
        TASKS[args.task](ctx)
    except Exception as error:
        if not was_recorded(error):
            try:
                record_run(ctx, args.task, 0, 0, "failed", started)
            except Exception:
                log.exception("Could not record the failed run of %s", args.task)
        raise
    return 0

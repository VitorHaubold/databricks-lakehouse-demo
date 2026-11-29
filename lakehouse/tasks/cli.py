import argparse
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import partial

from pyspark.sql import SparkSession

from datamarts import stockout_risk
from lakehouse.config import ENVIRONMENTS, Names, catalog_for
from lakehouse.quality import Declared, declared_from_sql_dir, ops_declared, parse_create_tables
from lakehouse.runtime import CREATE_RUNS, TaskContext, record_run, was_recorded
from sources import m5, open_meteo

log = logging.getLogger(__name__)

# The columns every table of the pipeline must have, merged from what each package declares.
DECLARED: Declared = {
    **ops_declared(),
    **parse_create_tables(CREATE_RUNS.format(table="ops.pipeline_runs")),
    **m5.DECLARED,
    **open_meteo.DECLARED,
    **declared_from_sql_dir("conformed"),
    **stockout_risk.DECLARED,
}

# Every task of the job, merged from the sources and marts that own them. `dq_checks` also needs
# the declarations of every package, which only this module sees.
TASKS: dict[str, Callable[[TaskContext], int]] = {
    **open_meteo.TASKS,
    **m5.TASKS,
    **stockout_risk.TASKS,
    "dq_checks": partial(
        stockout_risk.dq_checks, declared=DECLARED, contract=stockout_risk.CONTRACT
    ),
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stockout-radar-task")
    parser.add_argument("--task", required=True, choices=sorted(TASKS))
    parser.add_argument("--env", required=True, choices=ENVIRONMENTS)
    parser.add_argument("--catalog", help="Defaults to the catalog of --env")
    parser.add_argument("--run-id", default="local")
    parser.add_argument("--as-of-date", default="", help="YYYY-MM-DD; empty means the latest")
    parser.add_argument("--landing-root", help="Local tests only: replaces the landing volumes")
    parser.add_argument("--checkpoint-root", help="Local tests only: replaces the checkpoints")
    parser.add_argument("--no-autoloader", action="store_true", help="Local tests only")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one job task. A failure is recorded in `ops.pipeline_runs` and raised again.

    `python_wheel_task` ignores return values, so a failed task must raise to fail the job.
    """
    logging.basicConfig(level=logging.INFO)
    args = _parser().parse_args(argv)
    ctx = TaskContext(
        spark=SparkSession.builder.getOrCreate(),
        names=Names(args.catalog or catalog_for(args.env)),
        env=args.env,
        run_id=args.run_id,
        as_of_date=date.fromisoformat(args.as_of_date) if args.as_of_date else None,
        landing_root=args.landing_root,
        checkpoint_root=args.checkpoint_root,
        autoloader=not args.no_autoloader,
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

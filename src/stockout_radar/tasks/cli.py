import argparse
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime

from pyspark.sql import SparkSession

from stockout_radar.config import ENVIRONMENTS, Names, catalog_for
from stockout_radar.tasks.bronze_tasks import bronze_m5, bronze_weather
from stockout_radar.tasks.context import TaskContext
from stockout_radar.tasks.ingest_tasks import ingest_weather
from stockout_radar.tasks.quality_tasks import dq_checks, reconcile
from stockout_radar.tasks.runs import record_run, was_recorded
from stockout_radar.tasks.silver_tasks import (
    silver_reference,
    silver_sales_daily,
    silver_weather_daily,
)
from stockout_radar.tasks.simulation_tasks import simulate_inventory

log = logging.getLogger(__name__)

TASKS: dict[str, Callable[[TaskContext], int]] = {
    "ingest_weather": ingest_weather,
    "bronze_m5": bronze_m5,
    "bronze_weather": bronze_weather,
    "silver_reference": silver_reference,
    "silver_sales_daily": silver_sales_daily,
    "silver_weather_daily": silver_weather_daily,
    "simulate_inventory": simulate_inventory,
    "reconcile": reconcile,
    "dq_checks": dq_checks,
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

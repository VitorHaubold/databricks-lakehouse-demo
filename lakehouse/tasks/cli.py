import argparse
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from databricks.sdk import WorkspaceClient
from pyspark.sql import SparkSession

from lakehouse.config import ENVIRONMENTS, Names, catalog_for
from lakehouse.context.restart import restart_app
from lakehouse.context.task import context_graph
from lakehouse.runtime import TaskContext, record_run, tracked, was_recorded
from lakehouse.tasks.discovery import discover, platform_declared
from lakehouse.tasks.dq import dq_checks
from lakehouse.validate import read_job_files

log = logging.getLogger(__name__)

JOBS_TASKS = ("dq_checks", "context_graph")  # the tasks that read the job folders


def _dq_checks(jobs_dir: Path) -> Callable[[TaskContext], int]:
    """`dq_checks` on what the job folders under `jobs_dir` declare, found when the task runs."""

    def run(ctx: TaskContext) -> int:
        found = discover(jobs_dir, base=platform_declared())
        return dq_checks(ctx, found.declared, found.contract)

    return run


def _context_graph(jobs_dir: Path) -> Callable[[TaskContext], int]:
    """`context_graph` on the job files under `jobs_dir`; the wheel's version is `min_version`."""

    def run(ctx: TaskContext) -> int:
        files = read_job_files(jobs_dir)
        if not files:
            raise ValueError(f"no job folders under {jobs_dir}")
        return context_graph(ctx, files, version("lakehouse-platform"))

    return run


def _restart_context_app(app_name: str) -> Callable[[TaskContext], int]:
    """Stop and start the Databricks App `app_name`, as the identity the job runs as."""

    def run(ctx: TaskContext) -> int:
        return tracked(ctx, "restart_context_app", lambda: restart_app(WorkspaceClient(), app_name))

    return run


def build_tasks(
    jobs_dir: Path | None, app_name: str | None = None
) -> dict[str, Callable[[TaskContext], int]]:
    """What the wheel tasks of the bundle can run: `restart_context_app` for the App `app_name`,
    and, when `jobs_dir` is given, `dq_checks` and `context_graph` over the job folders under it.

    Nothing is read from disk until a task runs, and an empty `jobs_dir` fails the task.
    """
    tasks = {}
    if app_name is not None:
        tasks["restart_context_app"] = _restart_context_app(app_name)
    if jobs_dir is not None:
        tasks |= {"dq_checks": _dq_checks(jobs_dir), "context_graph": _context_graph(jobs_dir)}
    return tasks


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lakehouse-task")
    parser.add_argument("--task", required=True)
    parser.add_argument("--env", required=True, choices=ENVIRONMENTS)
    parser.add_argument(
        "--jobs-dir", type=Path, help=f"The folder holding the jobs (required by {JOBS_TASKS})"
    )
    parser.add_argument("--app-name", help="The App restart_context_app restarts (required by it)")
    parser.add_argument("--catalog", help="The catalog; or pass --domain for <env>_<domain>")
    parser.add_argument("--domain", help="With --env, gives the catalog when --catalog is absent")
    parser.add_argument("--run-id", default="local")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one wheel task. A failure is recorded in `ops.pipeline_runs` and raised again.

    `python_wheel_task` ignores return values, so a failed task must raise to fail the job.
    """
    logging.basicConfig(level=logging.INFO)
    parser = _parser()
    args = parser.parse_args(argv)
    if args.task in JOBS_TASKS and args.jobs_dir is None:
        parser.error(f"argument --jobs-dir is required for --task {args.task}")
    if args.task == "restart_context_app" and args.app_name is None:
        parser.error("argument --app-name is required for --task restart_context_app")
    if not (args.catalog or args.domain):
        parser.error("a catalog is required: pass --catalog, or --domain for <env>_<domain>")
    tasks = build_tasks(args.jobs_dir, args.app_name)
    if args.task not in tasks:
        parser.error(f"argument --task: invalid choice: {args.task!r} ({sorted(tasks)})")
    ctx = TaskContext(
        spark=SparkSession.builder.getOrCreate(),
        names=Names(args.catalog or catalog_for(args.env, args.domain)),
        env=args.env,
        run_id=args.run_id,
    )
    started = datetime.now(UTC)
    try:
        tasks[args.task](ctx)
    except Exception as error:
        if not was_recorded(error):
            try:
                record_run(ctx, args.task, 0, 0, "failed", started)
            except Exception:
                log.exception("Could not record the failed run of %s", args.task)
        raise
    return 0

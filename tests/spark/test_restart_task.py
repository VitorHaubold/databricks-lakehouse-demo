"""The restart_context_app wheel task with the Databricks API faked."""

from types import SimpleNamespace

import pytest

from lakehouse.runtime import TaskContext
from lakehouse.tasks import build_tasks, cli

pytestmark = pytest.mark.spark


def state(compute, app):
    return SimpleNamespace(
        compute_status=SimpleNamespace(state=SimpleNamespace(value=compute), message=""),
        app_status=SimpleNamespace(state=SimpleNamespace(value=app), message=""),
    )


class StoppedApp:
    """An App that is already stopped and runs as soon as it is started."""

    def __init__(self):
        self.started = None

    def get(self, name):
        return state("ACTIVE", "RUNNING") if self.started else state("STOPPED", "UNAVAILABLE")

    def start(self, name):
        self.started = name


def _runs(spark, names):
    rows = spark.table(names.table("pipeline_runs")).collect()
    return [(r["task_name"], r["status"]) for r in rows if r["task_name"] == "restart_context_app"]


def test_the_restart_is_recorded_in_pipeline_runs_without_a_jobs_dir(spark, names, monkeypatch):
    apps = StoppedApp()
    monkeypatch.setattr(cli, "WorkspaceClient", lambda: SimpleNamespace(apps=apps))

    ctx = TaskContext(spark, names, "dev", "acme", "r1")

    code = build_tasks(None, "my-app")["restart_context_app"](ctx)

    assert code is not None
    assert apps.started == "my-app"
    assert _runs(spark, names) == [("restart_context_app", "success")]

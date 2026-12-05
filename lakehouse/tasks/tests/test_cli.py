from types import SimpleNamespace

import pytest
from pyspark.sql import SparkSession

from lakehouse.tasks import build_tasks, cli, main

SPARK = object()


@pytest.fixture(autouse=True)
def fake_spark(monkeypatch):
    """No JVM in unit tests: the Spark runtime is an external dependency."""
    monkeypatch.setattr(SparkSession, "builder", SimpleNamespace(getOrCreate=lambda: SPARK))


@pytest.fixture
def jobs(tmp_path):
    """A `--jobs-dir` argument that is never read: the tests below replace the tasks."""
    return ["--jobs-dir", str(tmp_path), "--domain", "acme"]


def test_unknown_task_exits_2(jobs):
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "no_such_task", "--env", "dev", *jobs])
    assert exit_info.value.code == 2


def test_jobs_dir_is_required():
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "dq_checks", "--env", "dev", "--domain", "acme"])
    assert exit_info.value.code == 2


def test_the_wheel_tasks_are_dq_checks_context_graph_and_restart_context_app(tmp_path):
    assert set(build_tasks(tmp_path, "my-app")) == {
        "dq_checks",
        "context_graph",
        "restart_context_app",
    }


def test_only_the_tasks_that_read_the_job_folders_need_jobs_dir():
    assert set(build_tasks(None, "my-app")) == {"restart_context_app"}


def test_a_failed_restart_is_recorded_and_needs_no_jobs_dir(monkeypatch):
    class Apps:
        def get(self, name):
            raise RuntimeError(f"App {name} does not exist")

    seen = []
    monkeypatch.setattr(cli, "WorkspaceClient", lambda: SimpleNamespace(apps=Apps()))
    monkeypatch.setattr(cli, "record_run", lambda *args: seen.append(args))

    with pytest.raises(RuntimeError, match="App my-app does not exist"):
        main(
            [
                "--task",
                "restart_context_app",
                "--env",
                "staging",
                "--app-name",
                "my-app",
                "--domain",
                "acme",
            ]
        )

    assert [(r[1], r[4]) for r in seen] == [("restart_context_app", "failed")]


@pytest.mark.parametrize("task", ["dq_checks", "context_graph"])
def test_a_jobs_dir_without_jobs_fails_the_task_and_records_it(monkeypatch, tmp_path, task):
    recorded = []
    monkeypatch.setattr(cli, "record_run", lambda *args: recorded.append(args))

    with pytest.raises(ValueError, match="no job folders under"):
        main(["--task", task, "--env", "dev", "--jobs-dir", str(tmp_path), "--domain", "acme"])

    assert [(r[1], r[4]) for r in recorded] == [(task, "failed")]


def test_the_ops_namespace_comes_from_the_domain_and_env(monkeypatch, jobs):
    seen = []
    monkeypatch.setattr(
        cli,
        "build_tasks",
        lambda jobs_dir, app_name: {"recording": lambda ctx: seen.append(ctx) or 0},
    )

    assert main(["--task", "recording", "--env", "staging", *jobs]) == 0
    assert main(["--task", "recording", "--env", "dev", *jobs]) == 0

    assert [ctx.names.namespace for ctx in seen] == ["staging_ops.acme", "dev_ops.acme"]
    assert [(ctx.env, ctx.domain) for ctx in seen] == [("staging", "acme"), ("dev", "acme")]
    assert seen[0].run_id == "local"
    assert seen[0].spark is SPARK


def test_task_failure_propagates(monkeypatch, jobs):
    def failing(ctx):
        raise RuntimeError("boom")

    recorded = []
    monkeypatch.setattr(cli, "build_tasks", lambda jobs_dir, app_name: {"failing": failing})
    monkeypatch.setattr(cli, "record_run", lambda *args: recorded.append(args))

    with pytest.raises(RuntimeError, match="boom"):
        main(["--task", "failing", "--env", "dev", *jobs])

    assert len(recorded) == 1
    assert recorded[0][1] == "failing"
    assert recorded[0][4] == "failed"


def test_without_a_domain_the_task_exits_2_naming_it(tmp_path, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "dq_checks", "--env", "dev", "--jobs-dir", str(tmp_path)])
    assert exit_info.value.code == 2
    assert "--domain" in capsys.readouterr().err


def test_restart_needs_an_app_name(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "restart_context_app", "--env", "dev", "--domain", "acme"])
    assert exit_info.value.code == 2
    assert "--app-name" in capsys.readouterr().err

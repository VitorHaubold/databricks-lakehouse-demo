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


def test_the_wheel_tasks_are_dq_checks_and_context_graph(tmp_path):
    assert set(build_tasks(tmp_path)) == {"dq_checks", "context_graph"}
    assert build_tasks(None) == {}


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
        lambda jobs_dir: {"recording": lambda ctx: seen.append(ctx) or 0},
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
    monkeypatch.setattr(cli, "build_tasks", lambda jobs_dir: {"failing": failing})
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


@pytest.mark.parametrize("extra", [[], ["--app-name", "my-app"]])
def test_tasks_reject_restart(extra):
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "restart_context_app", "--env", "dev", "--domain", "acme", *extra])
    assert exit_info.value.code == 2

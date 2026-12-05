import json

import pytest
import yaml

from lakehouse.generate import main, write_all

SETTINGS = "description: A test job\nkind: source\n"
PLATFORM = "domain: acme\nproject: demo_project\n"


def make_job(root, name, settings=SETTINGS, steps=("01_load.ipynb",), table=None):
    """A job folder in a temporary repo; step files are minimal. `table` (`silver.a`) adds a SQL
    step that creates it through its parameter."""
    folder = root / "jobs" / name
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(settings)
    for step in steps:
        body = json.dumps({"cells": []}) if step.endswith(".ipynb") else "SELECT 1"
        (folder / step).write_text(body)
    if table:
        param, _, bare = table.partition(".")
        (folder / "09_create.sql").write_text(
            f"CREATE TABLE IF NOT EXISTS IDENTIFIER(:{param} || '.{bare}') (id INT) USING DELTA;\n"
        )
    return folder


def generate(root):
    if not (root / "platform.yml").exists():
        (root / "platform.yml").write_text(PLATFORM)
    return write_all(root, root)


def render(root, name):
    generate(root)
    text = (root / "resources" / "jobs" / f"{name}.job.yml").read_text()
    return yaml.safe_load(text)["resources"]["jobs"][name]


def pipeline_order(root):
    generate(root)
    text = (root / "resources" / "demo_project_pipeline.job.yml").read_text()
    tasks = yaml.safe_load(text)["resources"]["jobs"]["demo_project_pipeline"]["tasks"]
    return [task["task_key"] for task in tasks]


def test_a_job_folder_becomes_one_task_per_step_in_order(tmp_path):
    make_job(tmp_path, "x", steps=["01_ingest_x.ipynb", "02_silver_x.sql"])
    tasks = render(tmp_path, "x")["tasks"]
    assert [task["task_key"] for task in tasks] == ["ingest_x", "silver_x"]
    assert tasks[0]["notebook_task"] == {"notebook_path": "../../jobs/x/01_ingest_x.ipynb"}
    assert "depends_on" not in tasks[0]
    assert tasks[1]["depends_on"] == [{"task_key": "ingest_x"}]
    assert tasks[1]["sql_task"]["file"]["path"] == "../../jobs/x/02_silver_x.sql"
    sql_parameters = tasks[1]["sql_task"]["parameters"]
    assert sql_parameters["silver"] == "{{job.parameters.silver}}"
    assert sql_parameters["as_of_date"] == "{{job.parameters.as_of_date}}"
    assert all(task["timeout_seconds"] == 900 and task["max_retries"] == 1 for task in tasks)


def test_schedule_and_run_after_render(tmp_path):
    make_job(tmp_path, "a", SETTINGS + 'schedule: "0 0 5 * * ?"\n', table="silver.a")
    make_job(tmp_path, "b", SETTINGS + "run_after: [silver.a]\n")
    make_job(tmp_path, "c")
    a, b, c = (render(tmp_path, name) for name in "abc")
    assert a["schedule"] == {
        "quartz_cron_expression": "0 0 5 * * ?",
        "timezone_id": "UTC",
        "pause_status": "${var.schedule_pause_status}",
    }
    assert b["trigger"] == {
        "pause_status": "${var.schedule_pause_status}",
        "table_update": {
            "table_names": ["${var.env}_silver.${var.domain}.a"],
            "condition": "ANY_UPDATED",
        },
    }
    assert "schedule" not in c and "trigger" not in c


def test_job_gets_namespaces_of_its_kind(tmp_path):
    make_job(tmp_path, "feed")
    make_job(tmp_path, "risk", "description: A mart\nkind: mart\n")
    feed, risk = (
        {p["name"]: p["default"] for p in render(tmp_path, name)["parameters"]}
        for name in ("feed", "risk")
    )
    assert feed == {
        "as_of_date": "",
        "run_id": "{{job.run_id}}",
        "env": "${var.env}",
        "domain": "${var.domain}",
        "bronze": "${var.env}_bronze.feed",
        "silver": "${var.env}_silver.${var.domain}",
        "ops": "${var.env}_ops.${var.domain}",
        "landing": "/Volumes/${var.env}_bronze/feed/landing",
    }
    assert risk["gold"] == "${var.env}_gold.risk"
    assert risk["conformed"] == "${var.env}_gold.${var.domain}"
    assert "bronze" not in risk and "landing" not in risk


@pytest.mark.parametrize(
    ("steps", "needle"),
    [
        (["ingest.ipynb"], "ingest.ipynb"),
        (["01_a.ipynb", "01_b.sql"], "01_"),
        (["01_A.sql"], "01_A.sql"),
        (["01_a.ipynb", "notes.txt"], "notes.txt"),
    ],
)
def test_bad_step_names_are_named_in_the_error(tmp_path, steps, needle):
    make_job(tmp_path, "x", steps=steps)
    with pytest.raises(ValueError, match=needle) as error:
        generate(tmp_path)
    assert "NN_<what>" in str(error.value)


def test_source_format_notebook_is_rejected(tmp_path):
    make_job(tmp_path, "x", steps=["01_x.py"])
    with pytest.raises(ValueError, match=r"01_x\.py.*save it as Jupyter \(\.ipynb\)"):
        generate(tmp_path)


def test_readme_dotfiles_and_subfolders_are_ignored(tmp_path):
    folder = make_job(tmp_path, "x")
    (folder / "README.md").write_text("hi")
    (folder / ".hidden").write_text("")
    (folder / "scratch").mkdir()
    (folder / "scratch" / "anything.py").write_text("")
    make_job(tmp_path, "_generate_like")
    generate(tmp_path)
    assert sorted(p.name for p in (tmp_path / "resources" / "jobs").iterdir()) == ["x.job.yml"]


@pytest.mark.parametrize(
    "settings",
    [
        "",
        "schedule: '0 0 5 * * ?'\n",
        SETTINGS + "schedule: '0 0 5 * * ?'\nrun_after: [silver.a]\n",
        SETTINGS + "colour: red\n",
        SETTINGS + "run_after: [silver]\n",
        "description: x\nkind: gold\n",
    ],
)
def test_settings_errors(tmp_path, settings):
    make_job(tmp_path, "x", settings)
    with pytest.raises(ValueError, match=r"x/settings\.yml"):
        generate(tmp_path)


def test_a_folder_without_steps_or_settings_fails(tmp_path):
    make_job(tmp_path, "x", steps=[])
    with pytest.raises(ValueError, match=r"x.*no steps"):
        generate(tmp_path)
    (tmp_path / "jobs" / "x" / "01_a.sql").write_text("SELECT 1")  # an empty folder is no job
    (tmp_path / "jobs" / "x" / "settings.yml").unlink()
    with pytest.raises(ValueError, match=r"x/settings\.yml"):
        generate(tmp_path)


def test_run_after_unknown_table_fails(tmp_path):
    make_job(tmp_path, "x", SETTINGS + "run_after: [silver.nope]\n")
    make_job(tmp_path, "y", table="silver.other")
    with pytest.raises(ValueError, match=r"silver\.nope.*\bx\b|\bx\b.*silver\.nope"):
        generate(tmp_path)


def test_run_after_cycle_fails(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.b]\n", table="silver.a")
    make_job(tmp_path, "b", SETTINGS + "run_after: [silver.a]\n", table="silver.b")
    with pytest.raises(ValueError, match=r"cycle.*\[.a., .b.\]"):
        generate(tmp_path)


def test_the_pipeline_follows_run_after_and_breaks_ties_by_name(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.c]\n")
    make_job(tmp_path, "b")
    make_job(tmp_path, "c", table="silver.c")
    assert pipeline_order(tmp_path) == ["b", "c", "a", "dq_checks"]


def test_the_orchestrator_name_is_taken(tmp_path):
    make_job(tmp_path, "demo_project_pipeline")
    with pytest.raises(ValueError, match="demo_project_pipeline"):
        generate(tmp_path)


def test_the_context_job_name_is_taken(tmp_path):
    make_job(tmp_path, "demo_project_context")
    with pytest.raises(ValueError, match="demo_project_context"):
        generate(tmp_path)


def test_bad_folder_name_fails(tmp_path):
    make_job(tmp_path, "Bad-Name")
    with pytest.raises(ValueError, match="Bad-Name"):
        generate(tmp_path)


def test_generating_twice_gives_the_same_files_and_names_the_generator(tmp_path):
    make_job(tmp_path, "x", SETTINGS + 'schedule: "0 0 5 * * ?"\n', ["01_a.ipynb", "02_b.sql"])
    first = {path: path.read_text() for path in generate(tmp_path)}
    second = {path: path.read_text() for path in generate(tmp_path)}
    assert first == second
    assert first[tmp_path / "resources" / "jobs" / "x.job.yml"].startswith(
        "# Generated by lakehouse.generate from jobs/x/."
    )
    # Every header tells how to regenerate with the command that exists in the jobs repo.
    assert all("make jobs" not in text for text in first.values())
    assert all("lakehouse-generate" in text.split("resources:")[0] for text in first.values())


def test_write_all_writes_jobs_and_orchestrator_and_removes_stale_files(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.b]\n")
    make_job(tmp_path, "b", table="silver.b")
    (tmp_path / "resources" / "jobs").mkdir(parents=True)
    (tmp_path / "resources" / "jobs" / "gone.job.yml").write_text("old")
    written = generate(tmp_path)
    assert sorted(path.name for path in written) == [
        "a.job.yml",
        "b.job.yml",
        "demo_project_context.job.yml",
        "demo_project_pipeline.job.yml",
        "dev_house.sql",
        "house.yml",
    ]
    assert not (tmp_path / "resources" / "jobs" / "gone.job.yml").exists()
    pipeline = (tmp_path / "resources" / "demo_project_pipeline.job.yml").read_text()
    assert pipeline.index("task_key: b") < pipeline.index("task_key: a")
    assert pipeline.index("task_key: a") < pipeline.index("task_key: dq_checks")
    assert "- task_key: a\n          depends_on:\n            - task_key: b\n" in pipeline


def test_jobs_root_and_out_root_may_differ(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "platform.yml").write_text(PLATFORM)
    make_job(tmp_path / "in", "x")
    written = write_all(tmp_path / "in", tmp_path / "out")
    assert all(path.is_relative_to(tmp_path / "out") for path in written)
    assert not (tmp_path / "in" / "resources").exists()


def test_the_command_writes_under_the_jobs_root_and_reports_a_violation(tmp_path, capsys):
    make_job(tmp_path, "x")
    (tmp_path / "platform.yml").write_text(PLATFORM)
    assert main(["--jobs-root", str(tmp_path)]) == 0
    assert "wrote resources/jobs/x.job.yml" in capsys.readouterr().out
    assert (tmp_path / "resources" / "jobs" / "x.job.yml").is_file()

    make_job(tmp_path, "y", steps=["ingest.ipynb"])
    assert main(["--jobs-root", str(tmp_path)]) == 1
    assert "ingest.ipynb" in capsys.readouterr().err


def test_the_orchestrator_runs_the_jobs_as_one_chain_and_dq_checks_last(tmp_path):
    make_job(tmp_path, "x")
    make_job(tmp_path, "y")
    generate(tmp_path)
    path = tmp_path / "resources" / "demo_project_pipeline.job.yml"
    job = yaml.safe_load(path.read_text())["resources"]["jobs"]["demo_project_pipeline"]
    first, second, final = job["tasks"]
    assert first["run_job_task"]["job_id"] == "${resources.jobs.x.id}"
    assert "depends_on" not in first
    assert second["depends_on"] == [{"task_key": "x"}]
    assert final["task_key"] == "dq_checks" and final["run_if"] == "ALL_DONE"
    assert final["depends_on"] == [{"task_key": "x"}, {"task_key": "y"}]


def test_the_wheel_tasks_read_the_synced_jobs_folder(tmp_path):
    make_job(tmp_path, "x")
    generate(tmp_path)
    for name, task in (
        ("demo_project_pipeline", "dq_checks"),
        ("demo_project_context", "context_graph"),
    ):
        text = (tmp_path / "resources" / f"{name}.job.yml").read_text()
        job = yaml.safe_load(text)["resources"]["jobs"][name]
        [wheel] = [t for t in job["tasks"] if t["task_key"] == task]
        parameters = wheel["python_wheel_task"]["parameters"]
        assert parameters[parameters.index("--jobs-dir") + 1] == "${workspace.file_path}/jobs"


def test_notebook_tasks_install_the_wheel(tmp_path):
    make_job(tmp_path, "x", steps=["01_load.ipynb", "02_silver.sql"])
    job = render(tmp_path, "x")
    assert job["environments"] == [
        {
            "environment_key": "default",
            "spec": {"environment_version": "6", "dependencies": ["../../dist/*.whl"]},
        }
    ]
    notebook, sql = job["tasks"]
    assert notebook["environment_key"] == "default"
    assert "environment_key" not in sql

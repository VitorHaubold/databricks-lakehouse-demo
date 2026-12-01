import json

import generate_jobs
import orchestrator
import pytest
import yaml

SETTINGS = "description: A test job\n"


def make_job(root, name, settings=SETTINGS, steps=("01_load.ipynb",)):
    """A job folder in a temporary repo; step files are minimal."""
    folder = root / "jobs" / name
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(settings)
    for step in steps:
        body = json.dumps({"cells": []}) if step.endswith(".ipynb") else "SELECT 1"
        (folder / step).write_text(body)
    return folder


def render(root, name):
    job = next(job for job in generate_jobs.load(root) if job.name == name)
    return yaml.safe_load(generate_jobs.render_job(job))["resources"]["jobs"][name]


def test_a_job_folder_becomes_one_task_per_step_in_order(tmp_path):
    make_job(tmp_path, "x", steps=["01_ingest_x.ipynb", "02_silver_x.sql"])
    tasks = render(tmp_path, "x")["tasks"]
    assert [task["task_key"] for task in tasks] == ["ingest_x", "silver_x"]
    assert tasks[0]["notebook_task"]["notebook_path"] == "../../jobs/x/01_ingest_x.ipynb"
    assert tasks[0]["notebook_task"]["base_parameters"] == {
        "catalog": "${var.catalog}",
        "env": "${var.env}",
    }
    assert "depends_on" not in tasks[0]
    assert tasks[1]["depends_on"] == [{"task_key": "ingest_x"}]
    assert tasks[1]["sql_task"]["file"]["path"] == "../../jobs/x/02_silver_x.sql"
    assert tasks[1]["sql_task"]["parameters"] == {"catalog": "${var.catalog}"}
    assert all(task["timeout_seconds"] == 900 and task["max_retries"] == 1 for task in tasks)


def test_schedule_and_run_after_render(tmp_path):
    make_job(tmp_path, "a", SETTINGS + 'schedule: "0 0 5 * * ?"\n')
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
        "table_update": {"table_names": ["${var.catalog}.silver.a"], "condition": "ANY_UPDATED"},
    }
    assert "schedule" not in c and "trigger" not in c
    assert [p["name"] for p in c["parameters"]] == ["as_of_date", "run_id"]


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
        generate_jobs.load(tmp_path)
    assert "NN_<what>" in str(error.value)


def test_source_format_notebook_is_rejected(tmp_path):
    make_job(tmp_path, "x", steps=["01_x.py"])
    with pytest.raises(ValueError, match=r"01_x\.py.*save it as Jupyter \(\.ipynb\)"):
        generate_jobs.load(tmp_path)


def test_readme_dotfiles_and_subfolders_are_ignored(tmp_path):
    folder = make_job(tmp_path, "x")
    (folder / "README.md").write_text("hi")
    (folder / ".hidden").write_text("")
    (folder / "scratch").mkdir()
    (folder / "scratch" / "anything.py").write_text("")
    make_job(tmp_path, "_generate_like")
    assert [job.name for job in generate_jobs.load(tmp_path)] == ["x"]


@pytest.mark.parametrize(
    "settings",
    [
        "",
        "schedule: '0 0 5 * * ?'\n",
        SETTINGS + "schedule: '0 0 5 * * ?'\nrun_after: [silver.a]\n",
        SETTINGS + "colour: red\n",
        SETTINGS + "run_after: [silver]\n",
        SETTINGS + "landing_volume: maybe\n",
    ],
)
def test_settings_errors(tmp_path, settings):
    make_job(tmp_path, "x", settings)
    with pytest.raises(ValueError, match=r"x/settings\.yml"):
        generate_jobs.load(tmp_path)


def test_a_folder_without_steps_or_settings_fails(tmp_path):
    make_job(tmp_path, "x", steps=[])
    with pytest.raises(ValueError, match=r"x.*no steps"):
        generate_jobs.load(tmp_path)
    (tmp_path / "jobs" / "x" / "settings.yml").unlink()
    with pytest.raises(ValueError, match=r"x/settings\.yml"):
        generate_jobs.load(tmp_path)


def test_run_after_unknown_table_fails(tmp_path):
    make_job(tmp_path, "x", SETTINGS + "run_after: [silver.nope]\n")
    with pytest.raises(ValueError, match=r"silver\.nope.*\bx\b|\bx\b.*silver\.nope"):
        generate_jobs.ordered(generate_jobs.load(tmp_path), {"silver.other": "jobs.y"})


def test_run_after_cycle_fails(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.b]\n")
    make_job(tmp_path, "b", SETTINGS + "run_after: [silver.a]\n")
    declared_by = {"silver.a": "jobs.a", "silver.b": "jobs.b"}
    with pytest.raises(ValueError, match=r"cycle.*\[.a., .b.\]"):
        generate_jobs.ordered(generate_jobs.load(tmp_path), declared_by)


def test_ordered_follows_run_after_and_breaks_ties_by_name(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.c, silver.old]\n")
    make_job(tmp_path, "b")
    make_job(tmp_path, "c")
    declared_by = {"silver.c": "jobs.c", "silver.old": "sources.m5"}
    names = [job.name for job in generate_jobs.ordered(generate_jobs.load(tmp_path), declared_by)]
    assert names == ["b", "c", "a"]


@pytest.mark.parametrize(
    ("folder", "key"),
    [
        ("sources/m5", "source_m5"),
        ("conformed", "conformed_dimensions"),
        ("datamarts/z", "mart_z"),
    ],
)
def test_job_name_collision_fails(tmp_path, folder, key):
    (tmp_path / folder).mkdir(parents=True)
    (tmp_path / folder / "job.yml").write_text(
        f"resources:\n  jobs:\n    {key}:\n      name: {key}\n"
    )
    make_job(tmp_path, key)
    with pytest.raises(ValueError, match=key):
        generate_jobs.load(tmp_path)


def test_the_orchestrator_name_is_taken(tmp_path):
    make_job(tmp_path, "stockout_radar_pipeline")
    with pytest.raises(ValueError, match="stockout_radar_pipeline"):
        generate_jobs.load(tmp_path)


def test_bad_folder_name_fails(tmp_path):
    make_job(tmp_path, "Bad-Name")
    with pytest.raises(ValueError, match="Bad-Name"):
        generate_jobs.load(tmp_path)


def test_render_is_deterministic(tmp_path):
    make_job(tmp_path, "x", SETTINGS + 'schedule: "0 0 5 * * ?"\n', ["01_a.ipynb", "02_b.sql"])
    job = generate_jobs.load(tmp_path)[0]
    text = generate_jobs.render_job(job)
    assert text == generate_jobs.render_job(job)
    assert text.startswith("# Generated by scripts/generate_jobs.py from jobs/x/.")


def test_write_all_writes_jobs_and_orchestrator_and_removes_stale_files(tmp_path):
    make_job(tmp_path, "a", SETTINGS + "run_after: [silver.b]\n")
    make_job(tmp_path, "b")
    (tmp_path / "resources" / "jobs").mkdir(parents=True)
    (tmp_path / "resources" / "jobs" / "gone.job.yml").write_text("old")
    written = generate_jobs.write_all(tmp_path, declared_by={"silver.b": "jobs.b"})
    assert sorted(path.name for path in written) == [
        "a.job.yml",
        "b.job.yml",
        "stockout_radar_pipeline.job.yml",
    ]
    assert not (tmp_path / "resources" / "jobs" / "gone.job.yml").exists()
    pipeline = (tmp_path / "resources" / "stockout_radar_pipeline.job.yml").read_text()
    assert pipeline.index("task_key: b") < pipeline.index("task_key: a")
    assert pipeline.index("task_key: a") < pipeline.index("task_key: dq_checks")
    assert "- task_key: a\n          depends_on:\n            - task_key: b\n" in pipeline


def test_committed_job_files_are_up_to_date():
    root = generate_jobs.REPO_ROOT
    for job in generate_jobs.load(root):
        expected = generate_jobs.render_job(job)
        path = root / "resources" / "jobs" / f"{job.name}.job.yml"
        committed = path.read_text() if path.is_file() else None
        assert committed == expected, (
            f"{path.relative_to(root)} is stale or missing. Run `make jobs`, or Run all in "
            f"jobs/_generate. Expected content:\n\n{expected}"
        )
    on_disk = {p.name for p in (root / "resources" / "jobs").glob("*.job.yml")}
    assert on_disk == {f"{job.name}.job.yml" for job in generate_jobs.load(root)}


def test_the_orchestrator_runs_new_style_jobs_before_dq_checks(tmp_path):
    make_job(tmp_path, "x")
    text = orchestrator.render(tmp_path)
    assert text.index("- task_key: x\n") < text.index("- task_key: dq_checks")
    assert "job_id: ${resources.jobs.x.id}" in text
    assert "- task_key: x\n          run_job_task" in text  # first in the chain: no depends_on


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


def test_new_jobs_run_after_old_sources_and_before_conformed(tmp_path):
    for folder, key in (
        ("sources/a", "source_a"),
        ("conformed", "conformed_dimensions"),
        ("datamarts/m", "mart_m"),
    ):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "job.yml").write_text(
            f"resources:\n  jobs:\n    {key}:\n      name: {key}\n"
        )
    make_job(tmp_path, "w")
    text = orchestrator.render(tmp_path, ["w"])
    order = [
        text.index(f"- task_key: {key}\n")
        for key in ("source_a", "w", "conformed_dimensions", "mart_m", "dq_checks")
    ]
    assert order == sorted(order)
    assert (
        "- task_key: conformed_dimensions\n          depends_on:\n            - task_key: w\n"
        in text
    )


@pytest.mark.parametrize("owner", ["conformed", "datamarts.stockout_risk"])
def test_run_after_an_unconverted_mart_table_fails(tmp_path, owner):
    make_job(tmp_path, "x", SETTINGS + "run_after: [silver.t]\n")
    with pytest.raises(ValueError, match=rf"convert {owner} first"):
        generate_jobs.ordered(generate_jobs.load(tmp_path), {"silver.t": owner})

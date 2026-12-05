import json

import yaml

from lakehouse.generate import write_all


def _generate(tmp_path):
    (tmp_path / "platform.yml").write_text("domain: acme\nproject: demo_project\n")
    folder = tmp_path / "jobs" / "x"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text("description: A test job\nkind: source\n")
    (folder / "01_load.ipynb").write_text(json.dumps({"cells": []}))
    write_all(tmp_path, tmp_path)
    return tmp_path / "resources"


def test_the_context_job_runs_one_wheel_task_with_no_schedule_or_trigger(tmp_path):
    text = (_generate(tmp_path) / "demo_project_context.job.yml").read_text()
    job = yaml.safe_load(text)["resources"]["jobs"]["demo_project_context"]

    assert "schedule" not in job and "trigger" not in job
    [task] = job["tasks"]
    assert task["task_key"] == "context_graph"
    parameters = task["python_wheel_task"]["parameters"]
    assert parameters[:2] == ["--task", "context_graph"]
    assert task["python_wheel_task"]["package_name"] == "lakehouse_platform"
    assert task["python_wheel_task"]["entry_point"] == "lakehouse-task"
    assert parameters[parameters.index("--env") + 1] == "${var.env}"
    assert parameters[parameters.index("--domain") + 1] == "${var.domain}"
    assert {"--run-id", "--jobs-dir"} <= set(parameters)
    assert "--catalog" not in parameters


def test_pipeline_has_commit_parameter(tmp_path):
    text = (_generate(tmp_path) / "demo_project_pipeline.job.yml").read_text()
    job = yaml.safe_load(text)["resources"]["jobs"]["demo_project_pipeline"]

    assert {"name": "commit", "default": ""} in job["parameters"]
    [dq] = [t for t in job["tasks"] if t["task_key"] == "dq_checks"]
    parameters = dq["python_wheel_task"]["parameters"]
    assert parameters[parameters.index("--env") + 1] == "${var.env}"
    assert parameters[parameters.index("--domain") + 1] == "${var.domain}"
    assert "--catalog" not in parameters

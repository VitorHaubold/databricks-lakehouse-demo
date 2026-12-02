import json

import yaml

from lakehouse.generate import write_all


def _generate(tmp_path):
    folder = tmp_path / "jobs" / "x"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text("description: A test job\n")
    (folder / "01_load.ipynb").write_text(json.dumps({"cells": []}))
    write_all(tmp_path, tmp_path)
    return tmp_path / "resources"


def test_the_context_job_runs_one_wheel_task_with_no_schedule_or_trigger(tmp_path):
    text = (_generate(tmp_path) / "stockout_radar_context.job.yml").read_text()
    job = yaml.safe_load(text)["resources"]["jobs"]["stockout_radar_context"]

    assert "schedule" not in job and "trigger" not in job
    [task] = job["tasks"]
    assert task["task_key"] == "context_graph"
    parameters = task["python_wheel_task"]["parameters"]
    assert parameters[:2] == ["--task", "context_graph"]
    assert {"--catalog", "--env", "--run-id", "--jobs-dir"} <= set(parameters)

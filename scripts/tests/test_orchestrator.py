import orchestrator
import pytest


def make_repo(root, **folders):
    """A repo root with job files: folders maps 'datamarts/a' to the job key it defines."""
    for folder, key in folders.items():
        (root / folder).mkdir(parents=True)
        (root / folder / "job.yml").write_text(
            f"resources:\n  jobs:\n    {key}:\n      name: {key}\n"
        )
    return root


def test_committed_orchestrator_is_up_to_date():
    expected = orchestrator.render()
    committed = (orchestrator.REPO_ROOT / orchestrator.OUTPUT).read_text()
    assert committed == expected, (
        "resources/stockout_radar_pipeline.job.yml is stale. Paste this over "
        "resources/stockout_radar_pipeline.job.yml, or run `make orchestrator`:\n\n" + expected
    )


def test_chain_runs_jobs_then_conformed_then_marts(tmp_path):
    make_repo(
        tmp_path,
        **{
            "conformed": "conformed_dimensions",
            "datamarts/z": "mart_z",
            "datamarts/y": "mart_y",
            "datamarts/_draft": "mart_draft",
        },
    )
    assert orchestrator.child_keys(tmp_path, ["m5", "open_meteo"]) == [
        "m5",
        "open_meteo",
        "conformed_dimensions",
        "mart_y",
        "mart_z",
    ]
    text = orchestrator.render(tmp_path, ["m5", "open_meteo"])
    assert "mart_draft" not in text
    assert "- task_key: open_meteo\n          depends_on:\n            - task_key: m5\n" in text
    final = text[text.index("- task_key: dq_checks") :]
    assert final.count("- task_key: ") == 1 + 5 and "run_if: ALL_DONE" in final


def test_a_folder_without_job_file_is_skipped(tmp_path):
    make_repo(tmp_path, **{"datamarts/a": "mart_a"})
    (tmp_path / "datamarts" / "no_job").mkdir()
    assert orchestrator.child_keys(tmp_path) == ["mart_a"]


@pytest.mark.parametrize(
    "body", ["resources:\n  jobs:\n", "resources:\n  jobs:\n    one:\n      name: one\n    two:\n"]
)
def test_a_job_file_must_define_exactly_one_job(tmp_path, body):
    make_repo(tmp_path, **{"datamarts/a": "mart_a"})
    (tmp_path / "datamarts" / "a" / "job.yml").write_text(body)
    with pytest.raises(ValueError, match="exactly one job"):
        orchestrator.render(tmp_path, [])

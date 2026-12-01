import orchestrator


def test_committed_orchestrator_is_up_to_date():
    expected = orchestrator.render()
    committed = (orchestrator.REPO_ROOT / orchestrator.OUTPUT).read_text()
    assert committed == expected, (
        "resources/stockout_radar_pipeline.job.yml is stale. Paste this over "
        "resources/stockout_radar_pipeline.job.yml, or run `make jobs`:\n\n" + expected
    )


def test_the_jobs_run_as_one_chain_and_dq_checks_runs_last_whatever_happened():
    text = orchestrator.render(jobs=["m5", "open_meteo"])

    assert "- task_key: m5\n          run_job_task" in text  # first: no depends_on
    assert "- task_key: open_meteo\n          depends_on:\n            - task_key: m5\n" in text
    final = text[text.index("- task_key: dq_checks") :]
    assert final.count("- task_key: ") == 1 + 2 and "run_if: ALL_DONE" in final

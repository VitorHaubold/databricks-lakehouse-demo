import json

import pytest
from deploy_checks import check_sha, domain_for, main, staging_passed

SHA = "a" * 40
ROBOT = "11111111-2222-3333-4444-555555555555"
MAPPING = json.dumps({"me/jobs": "sample_retail"})


def run(result="SUCCESS", creator=ROBOT, commit=SHA):
    return {
        "state": {"result_state": result},
        "creator_user_name": creator,
        "job_parameters": [{"name": "commit", "value": commit}],
    }


def test_domain_for_registered_repo():
    assert domain_for("me/jobs", MAPPING) == "sample_retail"


def test_domain_for_unregistered_repo_raises():
    with pytest.raises(ValueError, match="other/repo"):
        domain_for("other/repo", MAPPING)


def test_domain_for_rejects_bad_mapping():
    with pytest.raises(ValueError, match="DOMAIN_REPOS"):
        domain_for("me/jobs", "")


def test_check_sha_accepts_full_sha():
    assert check_sha(SHA) == SHA


@pytest.mark.parametrize("sha", ["abc123", "A" * 40, "g" * 40, SHA + "0", "main"])
def test_check_sha_rejects_short(sha):
    with pytest.raises(ValueError, match="40"):
        check_sha(sha)


def test_staging_passed_for_matching_run():
    assert staging_passed([run(commit="b" * 40), run()], SHA, ROBOT)


def test_staging_passed_requires_matching_commit():
    assert not staging_passed([run(commit="b" * 40)], SHA, ROBOT)
    assert not staging_passed([], SHA, ROBOT)


def test_staging_passed_rejects_other_creator():
    assert not staging_passed([run(creator="someone@example.com")], SHA, ROBOT)


@pytest.mark.parametrize("result", ["SUCCESS_WITH_FAILURES", "FAILED", "CANCELED", None])
def test_staging_passed_rejects_success_with_failures(result):
    assert not staging_passed([run(result=result)], SHA, ROBOT)


def test_staging_passed_ignores_runs_without_parameters():
    assert not staging_passed([{"state": {"result_state": "SUCCESS"}}], SHA, ROBOT)


def test_cli_staging_passed_exit_codes(tmp_path):
    runs = tmp_path / "runs.json"
    runs.write_text(json.dumps([run()]))
    argv = ["staging-passed", str(runs), "--sha", SHA, "--robot"]
    assert main([*argv, ROBOT]) == 0
    assert main([*argv, "other"]) == 1


def test_cli_domain_for_prints_domain(capsys):
    assert main(["domain-for", "me/jobs", MAPPING]) == 0
    assert capsys.readouterr().out.strip() == "sample_retail"
    assert main(["domain-for", "x/y", MAPPING]) == 1

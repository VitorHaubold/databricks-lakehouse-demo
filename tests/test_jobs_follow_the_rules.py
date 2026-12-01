"""Every job folder in the repo follows the platform's rules (`lakehouse.validate`)."""

from pathlib import Path

from lakehouse.validate import read_job_files, validate

JOBS = Path(__file__).resolve().parents[1] / "jobs"


def test_the_jobs_follow_the_rules():
    files = read_job_files(JOBS)
    assert len(files) >= 20  # a wrong path would make an empty, passing check
    found = [f"{v.path}:{v.line} [{v.rule_id}] {v.message} ({v.fix})" for v in validate(files)]
    assert not found, "\n".join(found)

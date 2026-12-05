import argparse
from pathlib import Path

from lakehouse.validate.folders import read_job_files
from lakehouse.validate.run import validate


def main(argv: list[str] | None = None) -> int:
    """`lakehouse-validate <jobs_dir>`: print each violation, exit 1 on any."""
    parser = argparse.ArgumentParser(
        prog="lakehouse-validate", description="Check the job folders."
    )
    parser.add_argument("jobs_dir", type=Path, help="the folder that holds the job folders")
    args = parser.parse_args(argv)
    violations = validate(read_job_files(args.jobs_dir))
    for v in violations:
        where = v.path if v.line is None else f"{v.path}:{v.line}"
        print(f"{where} [{v.rule_id}] {v.message} ({v.fix})")
    return 1 if violations else 0

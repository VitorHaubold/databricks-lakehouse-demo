import argparse
from pathlib import Path

from lakehouse.validate.folders import read_job_files
from lakehouse.validate.run import validate


def main(argv: list[str] | None = None) -> int:
    """`stockout-validate <jobs_dir>`: print each violation, exit 1 when there are any."""
    parser = argparse.ArgumentParser(prog="stockout-validate", description="Check the job folders.")
    parser.add_argument("jobs_dir", type=Path, help="the folder that holds the job folders")
    violations = validate(read_job_files(parser.parse_args(argv).jobs_dir))
    for v in violations:
        where = v.path if v.line is None else f"{v.path}:{v.line}"
        print(f"{where} [{v.rule_id}] {v.message} ({v.fix})")
    return 1 if violations else 0

import argparse
import os
from pathlib import Path

from lakehouse.validate.folders import read_job_files
from lakehouse.validate.run import validate


def main(argv: list[str] | None = None) -> int:
    """`lakehouse-validate --domain <d> <jobs_dir>`: print each violation, exit 1 on any."""
    parser = argparse.ArgumentParser(
        prog="lakehouse-validate", description="Check the job folders."
    )
    parser.add_argument("jobs_dir", type=Path, help="the folder that holds the job folders")
    parser.add_argument(
        "--domain",
        default=os.environ.get("LAKEHOUSE_DOMAIN"),
        help="The catalog name without the environment (default: LAKEHOUSE_DOMAIN)",
    )
    args = parser.parse_args(argv)
    if not args.domain:
        parser.error("a domain is required: pass --domain or set LAKEHOUSE_DOMAIN")
    violations = validate(read_job_files(args.jobs_dir), args.domain)
    for v in violations:
        where = v.path if v.line is None else f"{v.path}:{v.line}"
        print(f"{where} [{v.rule_id}] {v.message} ({v.fix})")
    return 1 if violations else 0

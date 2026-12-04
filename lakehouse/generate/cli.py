import argparse
import sys
from pathlib import Path

from lakehouse.generate.jobs import write_all


def main(argv: list[str] | None = None) -> int:
    """The command `lakehouse-generate`: write `resources/` from the folders under `jobs/`.

    `--jobs-root` holds `jobs/` (default: the current folder); the files go under the same root
    unless `--out-root` says otherwise; `platform.yml` there gives `domain` and `project`.
    Prints a violation of the rules, and returns 1.
    """
    parser = argparse.ArgumentParser(prog="lakehouse-generate")
    parser.add_argument("--jobs-root", type=Path, default=Path())
    parser.add_argument("--out-root", type=Path, help="Defaults to --jobs-root")
    args = parser.parse_args(argv)
    out_root = args.out_root or args.jobs_root
    try:
        paths = write_all(args.jobs_root, out_root)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    for path in paths:
        print(f"wrote {path.relative_to(out_root)}")
    return 0

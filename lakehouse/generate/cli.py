import argparse
import sys
from pathlib import Path

from lakehouse.generate import orchestrator
from lakehouse.generate.house import render_dev_house, render_house
from lakehouse.generate.jobs import OUTPUT_DIR, load, ordered, owners, render_job, wheel, with_wheel
from lakehouse.generate.settings import read_settings

HOUSE = Path("resources/house.yml")
DEV_HOUSE = Path("resources/dev_house.sql")


def write_all(jobs_root: Path, out_root: Path) -> list[Path]:
    """Read `jobs_root/platform.yml` and `jobs_root/jobs`; write the job files, the orchestrator,
    the context job, `house.yml` and `dev_house.sql` under `out_root/resources`; drop stale job
    files; return the paths written. With a `version` in `platform.yml`, every job installs that
    platform release's wheel. Each `app.marts` entry must be a `mart` job."""
    settings = read_settings(jobs_root)
    url = wheel(settings.version)
    jobs = load(jobs_root, settings.project)
    kinds = {job.name: job.kind for job in jobs}
    if bad := [m for m in settings.app_marts or [] if kinds.get(m) != "mart"]:
        raise ValueError(f"platform.yml: `app.marts` names {bad}, which are not mart jobs")
    ordered_jobs = ordered(jobs, owners(jobs_root, jobs))
    out = out_root / OUTPUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    wanted = {f"{job.name}.job.yml" for job in jobs}
    for stale in out.glob("*.job.yml"):
        if stale.name not in wanted:
            stale.unlink()
    texts = {out / f"{job.name}.job.yml": with_wheel(render_job(job), url) for job in jobs}
    project = settings.project
    texts[out_root / orchestrator.output(project)] = with_wheel(
        orchestrator.render(project, [job.name for job in ordered_jobs]), url
    )
    texts[out_root / orchestrator.context_output(project)] = with_wheel(
        orchestrator.render_context(project), url
    )
    texts[out_root / HOUSE] = render_house(settings, jobs)
    texts[out_root / DEV_HOUSE] = render_dev_house(settings, jobs)
    for path, text in texts.items():
        path.write_text(text)
    return list(texts)


def main(argv: list[str] | None = None) -> int:
    """The command `lakehouse-generate`: write `resources/` from the folders under `jobs/`.

    `--jobs-root` holds `jobs/` and `platform.yml` (default: the current folder); the files go
    under the same root unless `--out-root` says otherwise. Prints a violation of the rules, and
    returns 1.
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

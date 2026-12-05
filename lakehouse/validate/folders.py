import re
from collections.abc import Iterable
from pathlib import Path

import yaml

from lakehouse.config import KINDS
from lakehouse.validate.rules import ALLOWED_KEYS, RUN_AFTER_LAYERS, Violation, found

NAME = re.compile(r"^[a-z][a-z0-9_]*$")
STEP = re.compile(r"^(\d{2})_([a-z0-9_]+)\.(ipynb|sql)$")
RUN_AFTER = re.compile(rf"^(?:{'|'.join(RUN_AFTER_LAYERS)})\.[a-z][a-z0-9_]*$")
NOT_STEPS = ("settings.yml", "README.md", "contract.json")


def step_names(names: Iterable[str]) -> tuple[str, ...]:
    """The step files among `names` (`NN_<what>.ipynb` or `.sql`), in number order."""
    return tuple(sorted(name for name in names if STEP.match(name)))


def task_key(step: str) -> str:
    """`01_load_x.ipynb` becomes `load_x`, the name of the step's task."""
    return step.split("_", 1)[1].rsplit(".", 1)[0]


def read_job_files(jobs_dir: Path) -> dict[str, str]:
    """The files directly inside each job folder, keyed `jobs/<name>/<file>`.

    Subfolders, dotfiles and folders starting with `_` are left out, as the generator does.
    """
    files = {}
    for folder in sorted(jobs_dir.iterdir()) if jobs_dir.is_dir() else []:
        if (
            not folder.is_dir()
            or folder.name.startswith(("_", "."))
            or folder.name == "__pycache__"
        ):
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file() and not path.name.startswith("."):
                key = path.relative_to(jobs_dir.parent).as_posix()
                files[key] = path.read_text(errors="replace")
    return files


def check_steps(folder: str, names: list[str]) -> list[Violation]:
    """The step file names of one job folder (`jobs/<name>`), without settings and the like."""
    violations = []
    numbers: dict[str, str] = {}
    steps = [name for name in sorted(names) if name not in NOT_STEPS]
    for name in steps:
        path = f"{folder}/{name}"
        match = STEP.match(name)
        if name.endswith(".py"):
            message = "source-format notebooks are not supported"
            violations.append(found("step.ipynb", path, message))
        elif not match:
            violations.append(found("step.name", path, "not a step or a known file"))
        elif match[1] in numbers:
            message = f"step number {match[1]}_ is already used by {numbers[match[1]]}"
            violations.append(found("step.number", path, message))
        else:
            numbers[match[1]] = name
    keys = [task_key(step) for step in step_names(steps)]
    if len(set(keys)) != len(keys):
        violations.append(found("step.task", folder, f"two steps make the same task name {keys}"))
    if not steps:
        violations.append(found("step.none", folder, "the folder has no steps"))
    return violations


def _trigger(data: dict) -> tuple[str, str] | None:
    if "schedule" in data and "run_after" in data:
        return "settings.trigger", "`schedule` and `run_after` are both set"
    return None


def _schedule(data: dict) -> tuple[str, str] | None:
    if data.get("schedule") is not None and not isinstance(data["schedule"], str):
        return "settings.schedule", "`schedule` is not a Quartz cron string"
    return None


def _run_after(data: dict) -> tuple[str, str] | None:
    tables = data.get("run_after", [])
    if not isinstance(tables, list) or not all(
        isinstance(table, str) and RUN_AFTER.match(table) for table in tables
    ):
        return "settings.run_after", "`run_after` is not a list of <layer>.<table> ids"
    return None


def _kind(data: dict) -> tuple[str, str] | None:
    if data.get("kind") not in KINDS:
        return "settings.kind", f"`kind` is {data.get('kind')!r}, not one of {', '.join(KINDS)}"
    return None


def _description(data: dict) -> tuple[str, str] | None:
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        return "settings.description", "`description` is missing or not text"
    return None


def check_settings(path: str, text: str | None) -> list[Violation]:
    """The `settings.yml` of one job folder; `text` is None when the file is missing."""
    if text is None:
        return [found("settings.missing", path, "the file is missing")]
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        return [found("settings.format", path, f"not valid YAML ({error})")]
    if not isinstance(data, dict):
        return [found("settings.format", path, "must be a mapping with `description` and `kind`")]
    problems = []
    if unknown := sorted(str(key) for key in set(data) - set(ALLOWED_KEYS)):
        problems.append(("settings.keys", f"unknown key(s) {unknown}"))
    checks = (_description, _kind, _trigger, _schedule, _run_after)
    problems += [problem for check in checks if (problem := check(data))]
    return [found(rule_id, path, message) for rule_id, message in problems]


def check_folder_name(folder: str) -> list[Violation]:
    """`job.name` for a folder `jobs/<name>`."""
    if NAME.match(folder.rsplit("/", 1)[-1]):
        return []
    return [found("job.name", folder, "the folder name is not a lower-case identifier")]


def job_kind(text: str | None) -> str | None:
    """The valid `kind` of a `settings.yml` text, or None (`check_settings` reports why)."""
    try:
        data = yaml.safe_load(text or "")
    except yaml.YAMLError:
        return None
    kind = data.get("kind") if isinstance(data, dict) else None
    return kind if kind in KINDS else None

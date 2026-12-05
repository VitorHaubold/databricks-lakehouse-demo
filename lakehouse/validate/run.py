from lakehouse.quality import Declared
from lakehouse.validate.folders import (
    STEP,
    check_folder_name,
    check_settings,
    check_steps,
    job_kind,
)
from lakehouse.validate.notebooks import Cell, check_linear, read_cells
from lakehouse.validate.references import check_table_names
from lakehouse.validate.rules import Violation, found
from lakehouse.validate.tables import (
    check_hard_coded,
    check_kind_params,
    check_one_owner,
    declared_by_file,
)


def _job_folders(files: dict[str, str]) -> dict[str, dict[str, str]]:
    """File name to text for each job folder `jobs/<name>`; other paths are not job files."""
    folders: dict[str, dict[str, str]] = {}
    for path, text in files.items():
        match path.split("/"):
            case ["jobs", folder, name] if not name.startswith("."):
                if not folder.startswith(("_", ".")) and folder != "__pycache__":
                    folders.setdefault(f"jobs/{folder}", {})[name] = text
    return folders


def _check_step(path: str, text: str, kind: str | None) -> tuple[list[Violation], Declared]:
    """The rules about the content of one step file, and the tables it creates. The parameters
    are checked against the job's `kind` when it has a valid one."""
    if path.endswith(".sql"):
        cells, violations = [Cell(None, text)], []
    else:
        try:
            cells = read_cells(text)
        except ValueError as error:
            return [found("notebook.parse", path, str(error))], {}
        violations = check_linear(path, cells)
    violations += check_hard_coded(path, cells) + check_table_names(path, cells, kind)
    if kind is not None:
        violations += check_kind_params(path, cells, kind)
    declared, unreadable = declared_by_file(path, text)
    if any(v.rule_id == "table.param" for v in violations):
        unreadable = []  # the same name, already reported with its line
    return violations + unreadable, declared


def validate(files: dict[str, str]) -> list[Violation]:
    """Check job files against every rule. `files` maps repo paths
    (`jobs/fuel_prices/02_bronze.ipynb`) to their text. Returns the violations, sorted; an empty
    list means the jobs follow the rules.

    Only files directly inside a `jobs/<name>/` folder count; `_*` folders, dotfiles and
    subfolders are not read, as in the generator.
    """
    violations: list[Violation] = []
    owned: dict[str, dict[str, str]] = {}
    for folder, texts in sorted(_job_folders(files).items()):
        violations += check_folder_name(folder)
        violations += check_steps(folder, list(texts))
        violations += check_settings(f"{folder}/settings.yml", texts.get("settings.yml"))
        kind = job_kind(texts.get("settings.yml"))
        owned[folder] = {}
        for name in sorted(n for n in texts if STEP.match(n)):
            found_here, declared = _check_step(f"{folder}/{name}", texts[name], kind)
            violations += found_here
            owned[folder].update({table: f"{folder}/{name}" for table in declared})
    violations += check_one_owner(owned)
    return sorted(violations, key=lambda v: (v.path, v.line or 0, v.rule_id, v.message))

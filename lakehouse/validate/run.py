from lakehouse.quality import Declared
from lakehouse.validate.folders import (
    STEP,
    check_folder_name,
    check_settings,
    check_steps,
)
from lakehouse.validate.notebooks import Cell, check_linear, read_cells
from lakehouse.validate.rules import Violation, found
from lakehouse.validate.tables import (
    check_create_names,
    check_hard_coded,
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


def _check_step(path: str, text: str, domain: str) -> tuple[list[Violation], Declared]:
    """The rules about the content of one step file, and the tables it creates."""
    if path.endswith(".sql"):
        cells = [Cell(None, text)]
        violations = check_hard_coded(path, cells, domain)
    else:
        try:
            cells = read_cells(text)
        except ValueError as error:
            return [found("notebook.parse", path, str(error))], {}
        violations = check_linear(path, cells) + check_hard_coded(path, cells, domain)
        violations += check_create_names(path, cells)
    declared, unreadable = declared_by_file(path, text)
    return violations + unreadable, declared


def validate(files: dict[str, str], domain: str) -> list[Violation]:
    """Check job files against every rule. `files` maps repo paths
    (`jobs/fuel_prices/02_bronze.ipynb`) to their text; `domain` is the catalog name without the
    environment (`dev_acme` is domain `acme`). Returns the violations, sorted; an empty list means
    the jobs follow the rules.

    Only files directly inside a `jobs/<name>/` folder count; `_*` folders, dotfiles and
    subfolders are not read, as in the generator.
    """
    violations: list[Violation] = []
    owned: dict[str, dict[str, str]] = {}
    for folder, texts in sorted(_job_folders(files).items()):
        violations += check_folder_name(folder)
        violations += check_steps(folder, list(texts))
        violations += check_settings(f"{folder}/settings.yml", texts.get("settings.yml"))
        owned[folder] = {}
        for name in sorted(n for n in texts if STEP.match(n)):
            found_here, declared = _check_step(f"{folder}/{name}", texts[name], domain)
            violations += found_here
            owned[folder].update({table: f"{folder}/{name}" for table in declared})
    violations += check_one_owner(owned)
    return sorted(violations, key=lambda v: (v.path, v.line or 0, v.rule_id, v.message))

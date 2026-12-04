import re

from lakehouse.quality import Declared, declared_from_steps
from lakehouse.validate.notebooks import Cell, where
from lakehouse.validate.rules import Violation, found

_CREATE = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([^\s(]+)", re.I
)


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith(("#", "--"))


def check_hard_coded(path: str, cells: list[Cell], domain: str) -> list[Violation]:
    """`catalog.hard_coded` for each line naming an environment's catalog (`<env>_<domain>`); the
    widget's default (`"dev_<domain>"` with no schema after it) and comment lines are fine."""
    pattern = re.compile(rf"\b(?:dev|staging|prod)_{re.escape(domain)}(?=[./])")
    violations = []
    for cell in cells:
        for number, line in enumerate(cell.source.split("\n"), start=1):
            if _is_comment(line) or not pattern.search(line):
                continue
            message = f"{where(cell, number)}: {line.strip()}"
            violations.append(found("catalog.hard_coded", path, message, number))
    return violations


def check_create_names(path: str, cells: list[Cell]) -> list[Violation]:
    """`table.create_catalog` for a notebook CREATE whose table name does not start from the
    catalog: it must be `{catalog}.<schema>.<table>` or a variable (checked where it is set)."""
    violations = []
    for cell in cells:
        source = "\n".join("" if _is_comment(line) else line for line in cell.source.split("\n"))
        for match in _CREATE.finditer(source):
            name = match[1]
            if name.startswith("{catalog}.") or re.fullmatch(r"\{\w+\}", name):
                continue
            line = source.count("\n", 0, match.start()) + 1
            message = f"{where(cell, line)}: {name} does not start from {{catalog}}"
            violations.append(found("table.create_catalog", path, message, line))
    return violations


def declared_by_file(path: str, text: str) -> tuple[Declared, list[Violation]]:
    """The tables one step file creates, or `table.create_catalog` when it cannot be read."""
    name = path.rsplit("/", 1)[-1]
    package = path.rsplit("/", 1)[0].replace("/", ".")
    try:
        return declared_from_steps(package, {name: text}), []
    except ValueError as error:
        return {}, [found("table.create_catalog", path, str(error))]


def check_one_owner(owned: dict[str, dict[str, str]]) -> list[Violation]:
    """`ownership.one_owner` for a table created by more than one job.

    `owned` maps each job folder (`jobs/a`) to its tables and the file that creates each.
    """
    owners: dict[str, list[str]] = {}
    for folder in sorted(owned):
        for table in owned[folder]:
            owners.setdefault(table, []).append(folder)
    violations = []
    for table, folders in sorted(owners.items()):
        for folder in folders[1:]:
            message = f"{table} is created by both {' and '.join(folders)}"
            violations.append(found("ownership.one_owner", owned[folder][table], message))
    return violations

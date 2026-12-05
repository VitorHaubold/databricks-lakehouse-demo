import re

from lakehouse.config import KINDS, LAYERS, kind_parameters
from lakehouse.quality import Declared, declared_from_steps
from lakehouse.validate.notebooks import Cell, where
from lakehouse.validate.references import LITERAL, code_of, line_of
from lakehouse.validate.rules import Violation, found

# Every parameter some kind gets, and the v2 `catalog`: a step may read only its kind's.
_PARAMETERS = {"catalog"} | {p for kind in KINDS for p in kind_parameters(kind)}
_WIDGET = re.compile(r"dbutils\.widgets\.\w+\(\s*[\"'](\w+)[\"']")
_MARKER = re.compile(r"(?<![:\w]):(\w+)")
# A layer catalog built from pieces: `_<layer>` right after a placeholder (an f-string `env`
# or a bundle variable) or at the start of a string literal (`:env || '_bronze.x'`).
_BUILT = re.compile(rf"(?:\}}|['\"])_(?:{'|'.join(LAYERS)})\b")


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith(("#", "--"))


def check_hard_coded(path: str, cells: list[Cell]) -> list[Violation]:
    """`catalog.hard_coded` for each line naming an environment's layer catalog (`<env>_<layer>`)
    or building one from pieces (`{env}_<layer>`, `'_<layer>`); comment lines are fine."""
    violations = []
    for cell in cells:
        for number, line in enumerate(cell.source.split("\n"), start=1):
            if not _is_comment(line) and (LITERAL.search(line) or _BUILT.search(line)):
                message = f"{where(cell, number)}: {line.strip()}"
                violations.append(found("catalog.hard_coded", path, message, number))
    return violations


def check_kind_params(path: str, cells: list[Cell], kind: str) -> list[Violation]:
    """`table.kind_param` for a widget (notebook) or `:name` marker (SQL) of a parameter that
    jobs of `kind` do not get."""
    allowed = set(kind_parameters(kind))
    violations = []
    for cell in cells:
        code = code_of(cell, cell.number is not None)
        pattern = _WIDGET if cell.number is not None else _MARKER
        for match in pattern.finditer(code):
            if match[1] in _PARAMETERS - allowed:
                line = line_of(code, match.start())
                message = f"{where(cell, line)}: a {kind} job gets no parameter {match[1]}"
                violations.append(found("table.kind_param", path, message, line))
    return violations


def declared_by_file(path: str, text: str) -> tuple[Declared, list[Violation]]:
    """The tables one step file creates, or `table.param` when it cannot be read."""
    job, name = path.split("/")[-2:]
    try:
        return declared_from_steps(job, {name: text}), []
    except ValueError as error:
        return {}, [found("table.param", path, str(error))]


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

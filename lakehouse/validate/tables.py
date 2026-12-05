import re

from lakehouse.config import ENVIRONMENTS, KINDS, LAYERS, kind_parameters
from lakehouse.quality import Declared, declared_from_steps
from lakehouse.validate.notebooks import Cell, where
from lakehouse.validate.rules import Violation, found

_LITERAL = re.compile(rf"\b(?:{'|'.join(ENVIRONMENTS)})_(?:{'|'.join(LAYERS)})\b")
# Every parameter some kind gets, and the v2 `catalog`: a step may read only its kind's.
_PARAMETERS = {"catalog"} | {p for kind in KINDS for p in kind_parameters(kind)}
_WIDGET = re.compile(r"dbutils\.widgets\.\w+\(\s*[\"'](\w+)[\"']")
_MARKER = re.compile(r"(?<![:\w]):(\w+)")
# `FROM x`, `JOIN x`, `INTO x`, `UPDATE x`, `TABLE x`, `VIEW x`: the name of a table or view.
_REFERENCE = r"\b(?:FROM|JOIN|INTO|OVERWRITE|UPDATE|TABLE|VIEW)\s+(?:TABLE\s+)?" + (
    r"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?([A-Za-z_`][\w`]*(?:\.[A-Za-z_`][\w`]*)*)(?![\w.(`])"
)
_SQL_REFERENCE = re.compile(_REFERENCE, re.I)
_NOTEBOOK_REFERENCE = re.compile(_REFERENCE)  # SQL in Python strings is written in capitals
_READ_CALL = re.compile(r"\b(?:table|saveAsTable|toTable|forName)\(\s*f?[\"']([\w.]+)[\"']")
# `FROM` that is not a table: EXTRACT(DAY FROM d), TRIM(x FROM s), IS DISTINCT FROM x.
_NOT_A_TABLE = re.compile(
    r"(\b(?:EXTRACT|TRIM|SUBSTRING|SUBSTR|POSITION|OVERLAY)\s*\([^()]*?|\bDISTINCT\s+)\bFROM\b",
    re.I,
)
_PARAM_USE = re.compile(r"\bUSE\s+IDENTIFIER\(\s*:\w+\s*\)", re.I)
_OTHER_USE = re.compile(r"\bUSE\s+(?!IDENTIFIER\(\s*:\w+\s*\))[^;\n]*", re.I)
# A CTE (`recent AS (`) or a temporary view: names a SQL step may use bare.
_LOCAL_NAME = re.compile(
    r"\b(\w+)\s+AS\s*\(|\bTEMP(?:ORARY)?\s+VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)", re.I
)
_KEYWORDS = {"if", "values", "lateral", "identifier", "stream", "select", "set", "table"}


def _is_comment(line: str) -> bool:
    return line.lstrip().startswith(("#", "--"))


_SQL_STRING = re.compile(r"'(?:[^'\\]|\\.)*'")


def _code(cell: Cell, python: bool) -> str:
    """The cell with comment lines (and, for Python, import lines) blanked, and in SQL the text
    of string literals (`COMMENT 'read from the API'`); lines and offsets stay where they were."""
    skip = ("#", "--", "from ", "import ") if python else ("--",)
    lines = cell.source.split("\n")
    code = "\n".join("" if line.lstrip().startswith(skip) else line for line in lines)
    if python:
        return code
    return _SQL_STRING.sub(lambda m: "".join(c if c == "\n" else " " for c in m[0]), code)


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def check_hard_coded(path: str, cells: list[Cell]) -> list[Violation]:
    """`catalog.hard_coded` for each line naming an environment's layer catalog (`<env>_<layer>`);
    comment lines are fine."""
    violations = []
    for cell in cells:
        for number, line in enumerate(cell.source.split("\n"), start=1):
            if not _is_comment(line) and _LITERAL.search(line):
                message = f"{where(cell, number)}: {line.strip()}"
                violations.append(found("catalog.hard_coded", path, message, number))
    return violations


def check_kind_params(path: str, cells: list[Cell], kind: str) -> list[Violation]:
    """`table.kind_param` for a widget (notebook) or `:name` marker (SQL) of a parameter that
    jobs of `kind` do not get."""
    allowed = set(kind_parameters(kind))
    violations = []
    for cell in cells:
        code = _code(cell, cell.number is not None)
        pattern = _WIDGET if cell.number is not None else _MARKER
        for match in pattern.finditer(code):
            if match[1] in _PARAMETERS - allowed:
                line = _line(code, match.start())
                message = f"{where(cell, line)}: a {kind} job gets no parameter {match[1]}"
                violations.append(found("table.kind_param", path, message, line))
    return violations


def _bare(path: str, cell: Cell, code: str, index: int, problem: str) -> Violation:
    line = _line(code, index)
    return found("table.param", path, f"{where(cell, line)}: {problem}", line)


def check_table_names(path: str, cells: list[Cell]) -> list[Violation]:
    """`table.param` for a table named without its parameter: a bare `layer.table` anywhere; in
    SQL also a `USE` that is not `USE IDENTIFIER(:<param>)`, and a bare name without one (CTEs
    and temporary views aside). A notebook may name its temporary views bare."""
    violations = []
    for cell in cells:
        python = cell.number is not None
        code = _NOT_A_TABLE.sub(lambda m: m[1] + "....", _code(cell, python))
        pattern = _NOTEBOOK_REFERENCE if python else _SQL_REFERENCE
        names = [(m[1], m.start(1)) for m in pattern.finditer(code)]
        names += [(m[1], m.start(1)) for m in _READ_CALL.finditer(code) if python]
        local = {name.lower() for pair in _LOCAL_NAME.findall(code) for name in pair if name}
        bare_ok = python or bool(_PARAM_USE.search(code))
        for name, index in names:
            if _LITERAL.match(name):
                continue  # `catalog.hard_coded` reports it
            if "." in name:
                violations.append(_bare(path, cell, code, index, f"{name} is a bare name"))
            elif not bare_ok and name.lower() not in local | _KEYWORDS:
                problem = f"{name} has no namespace parameter"
                violations.append(_bare(path, cell, code, index, problem))
        for match in [] if python else _OTHER_USE.finditer(code):
            problem = f"{match[0].strip()} does not name a parameter"
            violations.append(_bare(path, cell, code, match.start(), problem))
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

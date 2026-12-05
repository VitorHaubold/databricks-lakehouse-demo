"""`table.param`: every table a step reads or writes is named through a namespace parameter."""

import re

from lakehouse.config import ENVIRONMENTS, KINDS, LAYERS, kind_parameters, table_id
from lakehouse.validate.notebooks import Cell, where
from lakehouse.validate.rules import Violation, found


def _names_a_table(parameter: str) -> bool:
    try:
        return bool(table_id(parameter, "job", "t"))
    except ValueError:
        return False


# A layer catalog: `catalog.hard_coded` reports it, so `table.param` leaves it out.
LITERAL = re.compile(rf"\b(?:{'|'.join(ENVIRONMENTS)})_(?:{'|'.join(LAYERS)})\b")
# The parameters that hold a table namespace (`landing` is a path), by kind.
_NAMESPACES = {k: [p for p in kind_parameters(k) if _names_a_table(p)] for k in KINDS}
_ALL_NAMESPACES = {p for params in _NAMESPACES.values() for p in params}
# `FROM x`, `JOIN x`, `INTO x`, `UPDATE x`, `TABLE x`, `VIEW x`: the name of a table or view.
_REFERENCE = re.compile(
    r"\b(?:FROM|JOIN|INTO|OVERWRITE|UPDATE|TABLE|VIEW)\s+(?:TABLE\s+)?"
    r"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?([A-Za-z_`][\w`]*(?:\.[A-Za-z_`][\w`]*)*)(?![\w.(`{])",
    re.I,
)
_TABLE_CALL = re.compile(
    r"\b(?:table|saveAsTable|toTable|forName|insertInto)\(\s*[fF]?[\"']([\w.]+)[\"']"
)
_TEMP_VIEW = re.compile(
    r"\b(?:createOrReplaceTempView|createTempView|createOrReplaceGlobalTempView|"
    r"createGlobalTempView)\(\s*[\"'](\w+)[\"']|\bTEMP(?:ORARY)?\s+VIEW\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?(\w+)",
    re.I,
)
_CTE = re.compile(r"\b(\w+)\s+AS\s*\(", re.I)
# `FROM` that is not a table: EXTRACT(DAY FROM d), TRIM(x FROM s), IS DISTINCT FROM x.
_NOT_A_TABLE = re.compile(
    r"(\b(?:EXTRACT|TRIM|SUBSTRING|SUBSTR|POSITION|OVERLAY)\s*\([^()]*?|\bDISTINCT\s+)\bFROM\b",
    re.I,
)
_USE = re.compile(r"\bUSE\s+[^;\n]*", re.I)
_PARAM_USE = re.compile(r"USE\s+IDENTIFIER\(\s*:(\w+)\s*\)\s*", re.I)
_KEYWORDS = {"if", "values", "lateral", "identifier", "stream", "select", "set", "table"}
_SQL_STRING = re.compile(r"'(?:[^'\\]|\\.)*'")
# A Python string literal: the SQL a notebook runs, or a table name.
_PY_STRING = re.compile(r"[fFrRbBuU]*(\"\"\"|'''|\"|')((?:\\.|(?!\1).)*?)\1", re.S)
_SQL_CALL = re.compile(r"\.sql\(\s*$")
_SQL_MAGIC = re.compile(r"\s*%sql\b")


def _blank(match: re.Match) -> str:
    return "".join(c if c == "\n" else " " for c in match[0])


def code_of(cell: Cell, python: bool) -> str:
    """The cell with comment lines (and, for Python, import lines) blanked, and in SQL the text
    of string literals (`COMMENT 'read from the API'`); lines and offsets stay where they were."""
    skip = ("#", "--", "from ", "import ") if python else ("--",)
    lines = cell.source.split("\n")
    code = "\n".join("" if line.lstrip().startswith(skip) else line for line in lines)
    return code if python else _SQL_STRING.sub(_blank, code)


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _sql_names(sql: str, offset: int, strict: bool, usable: list[str], local: set[str]):
    """`(index, problem)` for each table of a SQL text not named through a namespace parameter.
    `strict` (a file, a `%sql` cell or a `spark.sql` argument) also refuses a `USE` of anything
    but a usable namespace parameter and, without one, a bare name that is no CTE or temp view."""
    sql = _NOT_A_TABLE.sub(lambda m: m[1] + "....", _SQL_STRING.sub(_blank, sql))
    uses = [m for m in _USE.finditer(sql)] if strict else []
    good = [m for m in uses if (p := _PARAM_USE.fullmatch(m[0])) and p[1] in usable]
    problems = [
        (offset + m.start(), f"{m[0].strip()} does not name a namespace parameter")
        for m in uses
        if m not in good
    ]
    local = local | {name.lower() for name in _CTE.findall(sql)}
    for match in _REFERENCE.finditer(sql):
        name, index = match[1], offset + match.start(1)
        if LITERAL.match(name):
            continue
        if "." in name:
            problems.append((index, f"{name} is a bare name"))
        elif strict and not good and name.lower() not in local | _KEYWORDS:
            problems.append((index, f"{name} has no namespace parameter"))
    return problems


def _notebook_names(code: str, usable: list[str], views: set[str]):
    problems = []
    for match in _TABLE_CALL.finditer(code):
        name = match[1]
        if not LITERAL.match(name) and ("." in name or name.lower() not in views):
            problems.append((match.start(1), f"{name} is not named through a namespace"))
    for match in _PY_STRING.finditer(code):
        strict = bool(_SQL_CALL.search(code, 0, match.start()))
        if strict or match[1] in ('"""', "'''"):
            problems += _sql_names(match[2], match.start(2), strict, usable, views)
    return problems


def check_table_names(path: str, cells: list[Cell], kind: str | None) -> list[Violation]:
    """`table.param` for a table named without its parameter: a bare `layer.table` anywhere; a
    `USE` that is not `USE IDENTIFIER(:<namespace of the kind>)`, and a bare name without one, in
    SQL (a file, a `%sql` cell, a `spark.sql` argument); a bare name in `spark.table`,
    `saveAsTable` and the like. CTEs and the notebook's temporary views may be named bare."""
    usable = _NAMESPACES[kind] if kind else sorted(_ALL_NAMESPACES)
    views = {v.lower() for c in cells for pair in _TEMP_VIEW.findall(c.source) for v in pair if v}
    violations = []
    for cell in cells:
        if cell.number is None or _SQL_MAGIC.match(cell.source):
            code = code_of(Cell(cell.number, _SQL_MAGIC.sub(_blank, cell.source, 1)), False)
            problems = _sql_names(code, 0, True, usable, views)
        else:
            code = code_of(cell, True)
            problems = _notebook_names(code, usable, views)
        for index, problem in problems:
            line = line_of(code, index)
            message = f"{where(cell, line)}: {problem}"
            violations.append(found("table.param", path, message, line))
    return violations

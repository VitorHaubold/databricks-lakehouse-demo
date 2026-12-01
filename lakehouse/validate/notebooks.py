import ast
import json
import re
from dataclasses import dataclass

from lakehouse.validate.rules import Violation, found

ALLOWED_FUNCTIONS = {"merge_batch", "simulate_series"}  # foreachBatch and applyInPandas
# A cell that starts with one of these magics is not Python from its first line to its last.
_FOREIGN_CELL = re.compile(r"\s*%%?(sql|md|sh|scala|r)\b")


@dataclass(frozen=True)
class Cell:
    """The text of a SQL file (`number` is None) or of one code cell of a notebook (from 1)."""

    number: int | None
    source: str


def read_cells(text: str) -> list[Cell]:
    """The code cells of a Jupyter notebook; `source` is a list of lines or one string.

    Raises `ValueError` when the text is not a notebook.
    """
    try:
        cells = json.loads(text)["cells"]
        return [
            Cell(
                number,
                cell["source"] if isinstance(cell["source"], str) else "".join(cell["source"]),
            )
            for number, cell in enumerate(cells, start=1)
            if cell["cell_type"] == "code"
        ]
    except (TypeError, KeyError, ValueError) as error:
        raise ValueError(f"not a Jupyter notebook ({error!r})") from error


def python_of(source: str) -> str:
    """The cell as Python: magic and shell lines blanked (so line numbers stay), and a whole
    `%sql`, `%md`, `%sh`, `%scala` or `%r` cell dropped."""
    if _FOREIGN_CELL.match(source):
        return ""
    lines = ["" if line.lstrip().startswith(("%", "!")) else line for line in source.split("\n")]
    return "\n".join(lines)


def where(cell: Cell, line: int) -> str:
    return f"line {line}" if cell.number is None else f"cell {cell.number}, line {line}"


def _problems(node: ast.AST) -> list[str]:
    if isinstance(node, ast.ClassDef):
        return [f"class {node.name}"]
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return []
    problems = [] if node.name in ALLOWED_FUNCTIONS else [f"def {node.name}"]
    return problems + [f"decorator on {node.name}"] * bool(node.decorator_list)


def check_linear(path: str, cells: list[Cell]) -> list[Violation]:
    """`notebook.linear` for each class, decorator and helper function; `notebook.parse` for a
    cell that is not valid Python."""
    violations = []
    for cell in cells:
        try:
            tree = ast.parse(python_of(cell.source))
        except SyntaxError as error:
            message = f"{where(cell, error.lineno or 1)}: {error.msg}"
            violations.append(found("notebook.parse", path, message, error.lineno))
            continue
        for node in ast.walk(tree):
            for problem in _problems(node):
                message = f"{where(cell, node.lineno)}: {problem}"
                violations.append(found("notebook.linear", path, message, node.lineno))
    return violations

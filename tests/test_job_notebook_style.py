"""Job notebooks are plain top-to-bottom scripts, not applications (see docs/ADDING_A_JOB.md)."""

import ast
import json
from pathlib import Path

import pytest

JOBS = Path(__file__).resolve().parents[1] / "jobs"
NOTEBOOKS = sorted(path for path in JOBS.glob("*/*.ipynb"))  # `_generate` is platform code
ALLOWED_FUNCTIONS = {"merge_batch", "simulate_series"}  # foreachBatch and applyInPandas
ADVICE = (
    "job notebooks are plain top-to-bottom scripts; the only functions allowed are the ones "
    "Spark calls for you: merge_batch (foreachBatch) and simulate_series (applyInPandas) "
    "(see docs/ADDING_A_JOB.md, 'How a step should look')"
)


def _problems(path: Path) -> list[str]:
    problems = []
    for number, cell in enumerate(json.loads(path.read_text())["cells"], start=1):
        if cell["cell_type"] != "code":
            continue
        lines = "".join(cell["source"]).split("\n")
        code = "\n".join("" if line.lstrip().startswith(("%", "!")) else line for line in lines)
        for node in ast.walk(ast.parse(code)):
            if not isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            where = f"{path.parent.name}/{path.name}, cell {number}, line {node.lineno}"
            if isinstance(node, ast.ClassDef):
                problems.append(f"{where}: class {node.name}")
            elif node.name not in ALLOWED_FUNCTIONS:
                problems.append(f"{where}: def {node.name}")
            if node.decorator_list:
                problems.append(f"{where}: decorator on {node.name}")
    return problems


def test_there_are_job_notebooks_to_check():
    assert len(NOTEBOOKS) >= 8


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_job_notebook_has_no_classes_decorators_or_helper_functions(path):
    problems = _problems(path)
    assert not problems, f"{ADVICE}:\n" + "\n".join(problems)

import json
import re
from collections.abc import Callable
from pathlib import Path

from lakehouse.config import table_id

# Column name -> type, as Spark prints it (`int`, `decimal(10,2)`); table key -> columns.
Columns = dict[str, str]
Declared = dict[str, Columns]

_TYPE_NAMES = {
    "integer": "int",
    "long": "bigint",
    "short": "smallint",
    "byte": "tinyint",
    "real": "float",
    "bool": "boolean",
    "dec": "decimal",
    "numeric": "decimal",
}
# The name of a created table: `IDENTIFIER(:p || '.t')`, `{var}`, `{p}.t` or a plain name.
_CREATE = re.compile(
    r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+(IDENTIFIER\([^)]*\)|[\w.{}]+)\s*\(", re.IGNORECASE
)
_IDENTIFIER = re.compile(r"IDENTIFIER\(\s*:(\w+)\s*\|\|\s*'\.(\w+)'\s*\)", re.IGNORECASE)
_USE = re.compile(r"USE\s+IDENTIFIER\(\s*:(\w+)\s*\)", re.IGNORECASE)
_TABLE_VARIABLE = re.compile(r'^\s*(\w+)\s*=\s*f"\{(\w+)\}\.(\w+)"', re.MULTILINE)
_PARAMETER_TABLE = re.compile(r"\{(\w+)\}\.(\w+)")
_VARIABLE = re.compile(r"\{(\w+)\}")
_CREATES_TABLE = re.compile(r"CREATE\s+(OR\s+REPLACE\s+)?TABLE\b", re.IGNORECASE)
_COLUMN = re.compile(
    r"\s*(\w+)\s+(.*?)(?:\s+(?:NOT\s+NULL|COMMENT|DEFAULT|GENERATED)\b.*)?\s*", re.DOTALL | re.I
)


def normalize_type(text: str) -> str:
    """A SQL type as Spark prints it: `INTEGER` is `int`, `DECIMAL` is `decimal(10,0)`."""
    compact = re.sub(r"\s+", "", text).lower()
    match = re.fullmatch(r"(\w+)(?:\((\d+)(?:,(\d+))?\))?", compact)
    if match is None:
        return compact  # array<double>, struct<...>
    name = _TYPE_NAMES.get(match[1], match[1])
    if name == "decimal":
        return f"decimal({match[2] or 10},{match[3] or 0})"
    return compact if match[2] else name


def _split_top_level(body: str) -> list[str]:
    """Split on commas outside quotes, parentheses and angle brackets (`STRUCT<a: INT, b: INT>`)."""
    parts, depth, start, quote, i = [], 0, 0, False, 0
    while i < len(body):
        char = body[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == "'":
                quote = False
        elif char == "'":
            quote = True
        elif char in "(<":
            depth += 1
        elif char in ")>":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    return [*parts, body[start:]]


def _without_line_comments(sql: str) -> str:
    """Drop `-- ...` comments, leaving quoted text alone."""
    kept = []
    for line in sql.splitlines():
        quote, cut = False, len(line)
        for i, char in enumerate(line):
            if char == "'":
                quote = not quote
            elif not quote and line.startswith("--", i):
                cut = i
                break
        kept.append(line[:cut])
    return "\n".join(kept)


def _closing_paren(text: str, start: int) -> int:
    """Index of the parenthesis that closes the one before `start`, skipping quoted text."""
    depth, quote, i = 1, False, start
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == "'":
                quote = False
        elif char == "'":
            quote = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("Unbalanced parentheses in a CREATE TABLE statement")


def parse_columns(definitions: list[str]) -> Columns:
    """Names and normalized types of `name TYPE [NOT NULL] [COMMENT '...']` definitions."""
    columns = {}
    for definition in definitions:
        match = _COLUMN.fullmatch(definition)
        if match is None:
            raise ValueError(f"Cannot read the column definition {definition!r}")
        columns[match[1]] = normalize_type(match[2])
    return columns


def _creates(text: str, key_of: Callable[[str], str]) -> Declared:
    """The columns of every `CREATE TABLE IF NOT EXISTS <name> (...)`, keyed `key_of(name)`."""
    declared: Declared = {}
    for match in _CREATE.finditer(text):
        body = text[match.end() : _closing_paren(text, match.end())]
        declared[key_of(match[1])] = parse_columns(_split_top_level(body))
    return declared


def parse_create_tables(sql: str) -> Declared:
    """Every `CREATE TABLE IF NOT EXISTS name (columns)` of the text, keyed by the name as
    written (`ops.dq_results`)."""
    return _creates(_without_line_comments(sql), lambda name: name)


def _table_id(path: str, parameter: str, job: str, table: str) -> str:
    try:
        return table_id(parameter, job, table)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _sql_declared(job: str, path: str, sql: str) -> Declared:
    """Tables a SQL step creates, named `IDENTIFIER(:<param> || '.<table>')`, or by a bare name
    after `USE IDENTIFIER(:<param>)`."""
    text = _without_line_comments(sql)
    use = _USE.search(text)

    def key_of(name: str) -> str:
        if match := _IDENTIFIER.fullmatch(name):
            return _table_id(path, match[1], job, match[2])
        if use and re.fullmatch(r"\w+", name):
            return _table_id(path, use[1], job, name)
        raise ValueError(f"{path}: name {name} as IDENTIFIER(:<param> || '.<table>')")

    return _creates(text, key_of)


def _notebook_code(text: str) -> str:
    """The code cells of a notebook as one text; `source` is a list of lines or one string."""
    cells = json.loads(text)["cells"]
    sources = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
    return "\n".join(sources)


def _notebook_declared(job: str, path: str, code: str) -> Declared:
    """Tables a notebook creates: each `CREATE TABLE IF NOT EXISTS {var} (...)` resolved through a
    `var = f"{<param>}.<table>"` line, or written inline as `{<param>}.<table>`. A notebook that
    creates no table is skipped."""
    if not _CREATES_TABLE.search(code):
        return {}
    variables = {m[1]: (m[2], m[3]) for m in _TABLE_VARIABLE.finditer(code)}

    def key_of(name: str) -> str:
        if match := _PARAMETER_TABLE.fullmatch(name):
            return _table_id(path, match[1], job, match[2])
        if match := _VARIABLE.fullmatch(name):
            if match[1] not in variables:
                raise ValueError(f'{path}: {match[1]} is not set as f"{{<param>}}.<table>"')
            return _table_id(path, variables[match[1]][0], job, variables[match[1]][1])
        raise ValueError(f'{path}: name {name} as f"{{<param>}}.<table>"')

    declared = _creates(code, key_of)
    if not declared and not variables:
        raise ValueError(f'{path} names no f"{{<param>}}.<table>" for a table it creates')
    return declared


def declared_from_steps(job: str, steps: dict[str, str]) -> Declared:
    """The tables created by the step files of job `job`, given as `{file name: text}` (`*.sql`,
    `*.ipynb`), keyed by table id (`silver.t`, `bronze.<job>.t`). Other files are skipped.
    `ValueError` names the file of a table that is not named through a parameter."""
    declared: Declared = {}
    for name, text in sorted(steps.items()):
        path = f"jobs/{job}/{name}"
        if name.endswith(".sql"):
            declared.update(_sql_declared(job, path, text))
        elif name.endswith(".ipynb"):
            declared.update(_notebook_declared(job, path, _notebook_code(text)))
    return declared


def declared_from_job_folder(folder: Path) -> Declared:
    """`declared_from_steps` of the step files (`*.sql`, `*.ipynb`) at the root of a job folder;
    the job is the folder's name. A job folder is not a Python package, so it is read from disk.
    """
    files = [path for path in Path(folder).iterdir() if path.suffix in (".sql", ".ipynb")]
    return declared_from_steps(Path(folder).name, {p.name: p.read_text() for p in files})

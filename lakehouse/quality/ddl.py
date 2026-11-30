import json
import re
from collections.abc import Mapping
from importlib import resources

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
_CREATE = re.compile(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([\w.]+)\s*\(", re.IGNORECASE)
_USE = re.compile(r"USE\s+IDENTIFIER\(\s*:catalog\s*\|\|\s*'\.(\w+)'\s*\)", re.IGNORECASE)
_TARGET = re.compile(r'target\s*=\s*f"\{catalog\}\.(\w+)\.(\w+)"')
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
    """Split on commas outside quotes and parentheses."""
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
        elif char == "(":
            depth += 1
        elif char == ")":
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


def parse_create_tables(sql: str) -> Declared:
    """Every `CREATE TABLE IF NOT EXISTS name (columns)` of the text, keyed `schema.table`.

    A bare name takes its schema from the file's `USE IDENTIFIER(:catalog || '.schema')` line;
    a qualified name keeps its last two parts.
    """
    text = _without_line_comments(sql)
    use = _USE.search(text)
    declared: Declared = {}
    for match in _CREATE.finditer(text):
        parts = match[1].split(".")
        if len(parts) == 1 and use is None:
            raise ValueError(f"No schema for table {match[1]!r}: add a USE line or qualify it")
        key = ".".join(parts[-2:]) if len(parts) > 1 else f"{use[1]}.{parts[0]}"
        body = text[match.end() : _closing_paren(text, match.end())]
        declared[key] = parse_columns(_split_top_level(body))
    return declared


def declared_from_specs(schema: str, specs: Mapping[str, tuple[str, list[str]]]) -> Declared:
    """The columns of silver-style table specs: table name -> (comment, column definitions)."""
    return {f"{schema}.{table}": parse_columns(cols) for table, (_, cols) in specs.items()}


def _sql_tables(package: str) -> Declared:
    """The tables created by `<package>/sql/*.sql`, read as package data."""
    folder = resources.files(package).joinpath("sql")
    declared: Declared = {}
    if folder.is_dir():
        for path in sorted(folder.iterdir(), key=lambda p: p.name):
            if path.name.endswith(".sql"):
                declared.update(parse_create_tables(path.read_text()))
    return declared


def _notebook_tables(package: str) -> Declared:
    """Tables the notebooks of `<package>/notebooks` create: their `CREATE TABLE IF NOT EXISTS
    {target}` statement, with `target` named in a `target = f"{catalog}.<schema>.<table>"` line.

    A notebook that creates no table (a landing notebook that only writes files) is skipped.
    """
    folder = resources.files(package).joinpath("notebooks")
    declared: Declared = {}
    if folder.is_dir():
        for path in sorted(folder.iterdir(), key=lambda p: p.name):
            if path.name.endswith(".ipynb"):
                cells = json.loads(path.read_text())["cells"]
                code = "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
                if not _CREATES_TABLE.search(code):
                    continue
                target = _TARGET.search(code)
                if target is None:
                    raise ValueError(f'{path.name} names no `target = f"{{catalog}}.s.t"` line')
                table = ".".join(target.groups())
                declared.update(parse_create_tables(code.replace("{target}", table)))
    return declared


def declared_from_package(package: str) -> Declared:
    """The tables a folder creates in SQL (`sql/*.sql`) or in notebooks (`notebooks/*.ipynb`).

    Both folders are optional, so a package with only SQL and notebooks is declared with no code.
    """
    return {**_sql_tables(package), **_notebook_tables(package)}

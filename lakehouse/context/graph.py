import json
import re
from dataclasses import dataclass, field

import yaml

from lakehouse.config import table_id
from lakehouse.quality import Declared, declared_from_steps
from lakehouse.validate import RULES, step_names, task_key


@dataclass(frozen=True)
class Node:
    """`kind` is job, step, table, volume or rule; ids look like `job:fuel_prices`,
    `step:fuel_prices/02_bronze`, `table:silver.items` (a table id: `silver.t`, `conformed.t`,
    `ops.t`, `bronze.<job>.t`, `gold.<job>.t`), `volume:landing.fuel_prices` and
    `rule:notebook.linear`."""

    id: str
    kind: str
    name: str
    attrs: dict[str, str] = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class Edge:
    """`kind` is OWNS, RUNS_AFTER, HAS_STEP, READS, WRITES or APPLIES_TO."""

    src: str
    dst: str
    kind: str


@dataclass(frozen=True)
class Graph:
    nodes: list[Node]
    edges: list[Edge]


# A read inside a step, named through a parameter: SQL (`FROM IDENTIFIER(:silver || '.items')`,
# or `FROM items` after `USE IDENTIFIER(:silver)`) or a notebook (`spark.table(f"{silver}.items")`,
# `FROM {silver}.items`, or a variable set as `items = f"{silver}.items"`).
_SQL_COMMENT = re.compile(r"--[^\n]*")
_CTE = re.compile(r"\b(\w+)\s+AS\s*\(", re.I)
_IDENTIFIER_READ = re.compile(
    r"\b(?:FROM|JOIN|USING)\s+IDENTIFIER\(\s*:(\w+)\s*\|\|\s*'\.(\w+)'\s*\)", re.I
)
_BARE_READ = re.compile(r"\b(?:FROM|JOIN)\s+([A-Za-z_]\w*)(?![\w.(])", re.I)
_USE = re.compile(r"USE\s+IDENTIFIER\(\s*:(\w+)\s*\)", re.I)
_VARIABLE = re.compile(r'^\s*(\w+)\s*=\s*f"\{(\w+)\}\.(\w+)"', re.M)
_PARAMETER_READ = re.compile(r"\b(?:FROM|JOIN)\s+\{(\w+)\}\.(\w+)", re.I)
_VARIABLE_READ = re.compile(r"\b(?:FROM|JOIN)\s+\{(\w+)\}(?!\.)", re.I)
_SPARK_TABLE = re.compile(
    r"\b(?:spark|session)\.(?:read\.|readStream\.)?table\("
    r'\s*(?:f"\{(\w+)\}\.(\w+)"|(\w+))\s*\)'
)


def _code_of(text: str) -> str:
    try:
        cells = json.loads(text)["cells"]
        return "\n".join("".join(c["source"]) for c in cells if c["cell_type"] == "code")
    except (ValueError, KeyError, TypeError):
        return ""


def _ids(job: str, pairs: list[tuple[str, str]]) -> set[str]:
    """The table ids of `(parameter, table)` pairs; a pair that names no table namespace (an
    unknown parameter) is the validator's to report."""
    ids = set()
    for parameter, table in pairs:
        try:
            ids.add(table_id(parameter, job, table))
        except ValueError:
            continue
    return ids


def _sql_reads(job: str, text: str, known: set[str]) -> set[str]:
    sql = _SQL_COMMENT.sub("", text)
    reads = _ids(job, _IDENTIFIER_READ.findall(sql))
    if use := _USE.search(sql):
        ctes = {name.lower() for name in _CTE.findall(sql)}
        bare = [name for name in _BARE_READ.findall(sql) if name.lower() not in ctes]
        reads |= _ids(job, [(use[1], name) for name in bare]) & known
    return reads


def _notebook_reads(job: str, text: str) -> set[str]:
    code = _code_of(text)
    variables = {name: (param, table) for name, param, table in _VARIABLE.findall(code)}
    pairs = _PARAMETER_READ.findall(code)
    for param, table, name in _SPARK_TABLE.findall(code):
        pairs.append((param, table) if param else variables.get(name, ("", "")))
    pairs += [variables.get(name, ("", "")) for name in _VARIABLE_READ.findall(code)]
    return _ids(job, pairs)


def _run_after(job: str, tables: object) -> list[str]:
    """The `run_after` entries that are table ids of the domain (`silver.t`, `conformed.t`,
    `ops.t`); others are the validator's to report."""
    entries = [str(t) for t in tables] if isinstance(tables, list) else []
    return [t for t in entries if "." in t and t in _ids(job, [tuple(t.split(".", 1))])]


def _settings(text: str | None) -> dict:
    try:
        data = yaml.safe_load(text or "")
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _created(job: str, name: str, text: str) -> Declared:
    """The tables a step creates; a step that cannot be read is the validator's to report."""
    try:
        return declared_from_steps(job, {name: text})
    except (ValueError, KeyError, TypeError):
        return {}


def _folders(files: dict[str, str]) -> dict[str, dict[str, str]]:
    """File name to text of each job folder; folders starting with `_` or `.` are not jobs."""
    folders: dict[str, dict[str, str]] = {}
    for path, text in sorted(files.items()):
        match path.split("/"):
            case ["jobs", folder, name] if not folder.startswith(("_", ".")):
                folders.setdefault(folder, {})[name] = text
    return folders


def _ordered(nodes: dict[str, Node], edges: dict[Edge, None]) -> Graph:
    """A graph with every edge end present as a node, sorted so equal graphs compare equal."""
    for edge in edges:
        for end in (edge.src, edge.dst):
            kind, _, name = end.partition(":")
            nodes.setdefault(end, Node(end, kind, name))
    return Graph(
        sorted(nodes.values(), key=lambda n: n.id),
        sorted(edges, key=lambda e: (e.kind, e.src, e.dst)),
    )


Parts = tuple[dict[str, Node], dict[Edge, None]]


def _add_step(
    job: str, name: str, text: str, parts: Parts, found: set[str], made: Declared
) -> None:
    nodes, edges = parts
    job_id, step_id = f"job:{job}", f"step:{job}/{name.rsplit('.', 1)[0]}"
    kind = "notebook" if name.endswith(".ipynb") else "sql"
    nodes[step_id] = Node(step_id, "step", task_key(name), {"file": name, "type": kind})
    edges[Edge(job_id, step_id, "HAS_STEP")] = None
    for table, columns in made.items():
        table_id = f"table:{table}"
        nodes[table_id] = Node(
            table_id, "table", table, {"owner": job, "columns": json.dumps(columns)}
        )
        edges[Edge(job_id, table_id, "OWNS")] = None
        edges[Edge(step_id, table_id, "WRITES")] = None
    for table in sorted(found - set(made)):
        edges[Edge(step_id, f"table:{table}", "READS")] = None


def _add_job(job: str, texts: dict[str, str], parts: Parts) -> None:
    nodes, edges = parts
    settings = _settings(texts.get("settings.yml"))
    job_id = f"job:{job}"
    attrs = {"description": str(settings.get("description", "")).strip()}
    for key in ("kind", "schedule"):
        if settings.get(key):
            attrs[key] = str(settings[key])
    nodes[job_id] = Node(job_id, "job", job, attrs)
    if settings.get("kind") == "source":
        volume_id = f"volume:landing.{job}"
        nodes[volume_id] = Node(volume_id, "volume", job, {"owner": job})
        edges[Edge(job_id, volume_id, "OWNS")] = None
    for table in _run_after(job, settings.get("run_after")):
        edges[Edge(job_id, f"table:{table}", "RUNS_AFTER")] = None


def _applies(topic: str, node: Node) -> bool:
    """Whether a rule of this topic checks the node: step files, by type. The rules about a
    whole job folder are nodes without edges, so a job with nothing declared has none either."""
    suffix = {"notebook_step": ".ipynb", "sql_step": ".sql"}.get(topic)
    return suffix is not None and node.attrs["file"].endswith(suffix)


def _add_rules(parts: Parts) -> None:
    nodes, edges = parts
    targets = [n for n in nodes.values() if n.kind == "step"]
    for rule in RULES:
        rule_id = f"rule:{rule.id}"
        nodes[rule_id] = Node(rule_id, "rule", rule.id, {"topic": rule.topic, "fix": rule.fix})
        for node in targets:
            if _applies(rule.topic, node):
                edges[Edge(rule_id, node.id, "APPLIES_TO")] = None


def build_graph(files: dict[str, str]) -> Graph:
    """The jobs, steps, tables, volumes and rules of job files (`read_job_files`) and how they
    connect. Reads are found by scanning the steps, so a table a step builds in a loop is missed.
    """
    folders = _folders(files)
    made = {
        (job, name): _created(job, name, texts[name])
        for job, texts in folders.items()
        for name in step_names(texts)
    }
    known = {table for tables in made.values() for table in tables}
    parts: Parts = ({}, {})
    for job, texts in folders.items():
        _add_job(job, texts, parts)
        for name in step_names(texts):
            if name.endswith(".sql"):
                found = _sql_reads(job, texts[name], known)
            else:
                found = _notebook_reads(job, texts[name])
            _add_step(job, name, texts[name], parts, found, made[job, name])
    _add_rules(parts)
    return _ordered(*parts)


def _of_job(node: Node, job: str) -> bool:
    """Whether a node is the job, one of its steps, or a table or volume it owns."""
    return (
        node.id == f"job:{job}"
        or node.id.startswith(f"step:{job}/")
        or (node.kind in ("table", "volume") and node.attrs.get("owner") == job)
    )


def merge(base: Graph, overlay: Graph) -> Graph:
    """`base` with every job that `overlay` has, replaced by the overlay's version.

    A job is replaced whole: its node, steps, tables and volume go, with the edges that start at
    them. Edges of other jobs that read its tables stay, and get a bare table node if the table
    is gone. Rules come from the overlay when it has them.
    """
    replaced = {n.name for n in overlay.nodes if n.kind == "job"}
    gone = {n.id for n in base.nodes if any(_of_job(n, job) for job in replaced)}
    nodes = {n.id: n for n in base.nodes if n.id not in gone}
    # A bare node (a table the overlay only reads) must not wipe what the base knows about it.
    nodes.update({n.id: n for n in overlay.nodes if n.attrs or n.id not in nodes})
    edges = dict.fromkeys(
        e
        for e in base.edges
        if e.src not in gone and not (e.kind == "APPLIES_TO" and e.dst in gone)
    )
    edges.update(dict.fromkeys(overlay.edges))
    return _ordered(nodes, edges)

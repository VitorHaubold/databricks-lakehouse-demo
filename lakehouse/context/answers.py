"""Answers that need no warehouse: the map, the rules, the validator and the graph."""

from collections.abc import Callable

from lakehouse.context.graph import Graph
from lakehouse.context.live import NAME, TABLE
from lakehouse.context.scaffold import KINDS, scaffold
from lakehouse.context.text import clip, fit
from lakehouse.validate import TOPICS, rules, validate

NEEDS_LOGIN = (
    "This needs a Databricks login: run `databricks auth login`, set DATABRICKS_CONFIG_PROFILE "
    "to that profile, and restart the server."
)
JOB_FILE = 2  # jobs/<name>/<file> has two slashes
NO_GRAPH = "No graph yet: log in (`databricks auth login`) or start the server where `jobs/` is."

MAP = """Lakehouse context server (start_here is this map). A job is a folder jobs/<name>/ \
with numbered steps (01_x.ipynb or 01_x.sql) and settings.yml. Ask before you write:
- get_rules(topic): the rules with ids. Topics: {topics}.
- scaffold_job(name, kind): the files of a new job; kind is source (landing, bronze, silver) \
or gold (SQL only).
- validate(files): check {{path: text}}; each violation comes with its fix.
- lineage(table), job_info(job): what writes, reads and waits for what. Tables are schema.table \
(silver.fuel_prices). Jobs only on your disk are included.
- describe_table(name, env): columns, comments, owner, row count. env: dev, staging (default), prod.
- job_status(name, env), explain_failure(run_id, env): latest runs and failed rules.
Login: {login}"""


def start_here(logged_in: bool, graph: Graph | None) -> str:
    login = "ok" if logged_in else NEEDS_LOGIN
    jobs = sorted(n.name for n in graph.nodes if n.kind == "job") if graph else []
    text = MAP.format(topics=", ".join(TOPICS), login=login)
    return clip(text + (f"\nJobs: {', '.join(jobs)}." if jobs else ""))


def get_rules(topic: str) -> str:
    if topic not in TOPICS:
        return f"Unknown topic. Topics: {', '.join(TOPICS)}."
    chosen = rules(topic)
    lines = [f"[{r.id}] {r.text} Fix: {r.fix}" for r in chosen]
    return fit(
        lines, lambda n: "More rules of this topic, cut: " + ", ".join(r.id for r in chosen[-n:])
    )


def _job_file_count(files: dict[str, str]) -> int:
    return sum(1 for path in files if path.startswith("jobs/") and path.count("/") == JOB_FILE)


def failed_rule_ids(files: dict[str, str], domain: str) -> list[str]:
    """The ids of the rules `check_files` reports for `files`, sorted, each once."""
    if _job_file_count(files) == 0:
        return []
    return sorted({v.rule_id for v in validate(files, domain)})


def check_files(files: dict[str, str], domain: str) -> str:
    """The validator on file contents keyed by repo path."""
    counted = _job_file_count(files)
    if counted == 0:
        return "No file under jobs/<name>/ was given: pass {path: text} with such paths."
    violations = validate(files, domain)
    if not violations:
        return f"No violations in {counted} job files."
    lines = [
        f"{v.path}{'' if v.line is None else f':{v.line}'} [{v.rule_id}] {v.message} Fix: {v.fix}"
        for v in violations
    ]
    return f"{len(violations)} violations:\n" + fit(lines, lambda n: f"... and {n} more.")


def scaffold_job(
    get_graph: Callable[[], Graph | None], name: str, kind: str, domain: str
) -> dict[str, str]:
    """The files of a new job, or {"error": ...} for a bad name or kind or a job that exists."""
    if not NAME.fullmatch(name) or kind not in KINDS:
        return {"error": f"name is a lower-case identifier; kind is one of {', '.join(KINDS)}."}
    if (graph := get_graph()) and any(n.id == f"job:{name}" for n in graph.nodes):
        return {"error": f"job {name} exists: read it with job_info instead."}
    return scaffold(name, kind, domain)


def _tables(graph: Graph, src: str, kind: str) -> list[str]:
    return sorted(
        e.dst.removeprefix("table:") for e in graph.edges if e.src == src and e.kind == kind
    )


def _step(step_id: str) -> str:
    return step_id.removeprefix("step:")


def lineage(get_graph: Callable[[], Graph | None], name: str) -> str:
    if not TABLE.fullmatch(name):
        return "Give the table as schema.table, for example silver.fuel_prices."
    if (graph := get_graph()) is None:
        return NO_GRAPH
    node = next((n for n in graph.nodes if n.id == f"table:{name}"), None)
    if node is None:
        like = sorted(
            n.name for n in graph.nodes if n.kind == "table" and name.split(".")[1] in n.name
        )
        return f"{name} is not in the graph." + (
            f" Similar: {', '.join(like[:6])}." if like else ""
        )
    writers = sorted(e.src for e in graph.edges if e.dst == node.id and e.kind == "WRITES")
    readers = sorted(e.src for e in graph.edges if e.dst == node.id and e.kind == "READS")
    waiting = sorted(
        e.src.removeprefix("job:")
        for e in graph.edges
        if e.dst == node.id and e.kind == "RUNS_AFTER"
    )
    # The platform's `ops` tables (rule results, watermarks) are bookkeeping, not data a table is
    # built from.
    upstream = sorted(
        {t for w in writers for t in _tables(graph, w, "READS") if not t.startswith("ops.")}
    )
    lines = [f"{name}: owned by job {node.attrs.get('owner', '?')}."]
    lines.append(f"Written by: {', '.join(_step(w) for w in writers) or 'no step'}.")
    lines.append(f"Built from: {', '.join(upstream) or 'nothing found'}.")
    reads = [
        f"{_step(r)} (writes {', '.join(_tables(graph, r, 'WRITES')) or 'nothing'})"
        for r in readers
    ]
    lines.append(f"Read by: {'; '.join(reads) or 'no step'}.")
    lines.append(f"Jobs that run after it: {', '.join(waiting) or 'none'}.")
    return clip("\n".join(lines))


def job_info(get_graph: Callable[[], Graph | None], name: str) -> str:
    if not NAME.fullmatch(name):
        return "Give the job name, for example fuel_prices."
    if (graph := get_graph()) is None:
        return NO_GRAPH
    node = next((n for n in graph.nodes if n.id == f"job:{name}"), None)
    if node is None:
        jobs = sorted(n.name for n in graph.nodes if n.kind == "job")
        return f"No job {name}. Jobs: {', '.join(jobs) or 'none'}."
    owned = sorted(
        e.dst.partition(":")[2] for e in graph.edges if e.src == node.id and e.kind == "OWNS"
    )
    steps = sorted(e.dst for e in graph.edges if e.src == node.id and e.kind == "HAS_STEP")
    files = {n.id: n.attrs.get("file", n.name) for n in graph.nodes if n.kind == "step"}
    reads = sorted({t for s in steps for t in _tables(graph, s, "READS")} - set(owned))
    after = _tables(graph, node.id, "RUNS_AFTER")
    if "schedule" in node.attrs:
        when = f"schedule {node.attrs['schedule']}"
    else:
        when = f"runs after {', '.join(after)}" if after else "no schedule and no run_after"
    lines = [f"{name}: {node.attrs.get('description', '')} ({when})."]
    lines.append(f"Steps: {', '.join(files[s] for s in steps) or 'none'}.")
    lines.append(f"It owns {', '.join(owned) or 'nothing'}.")
    lines.append(f"It reads {', '.join(reads) or 'nothing'}.")
    return clip("\n".join(lines))

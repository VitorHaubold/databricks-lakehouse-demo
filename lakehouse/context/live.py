"""Answers that need the warehouse: the staging graph, live table facts and run history.

Every name that goes into SQL is checked against a pattern first (`fullmatch`), so no quote or
semicolon from a tool argument can reach a statement.
"""

import json
import re
from collections.abc import Callable

from lakehouse.config import ops_names, resolve
from lakehouse.context.graph import Edge, Graph, Node
from lakehouse.context.text import clip
from lakehouse.context.warehouse import QueryError

Query = Callable[[str], list[dict]]

ENVS = ("dev", "staging", "prod")
# A table id: `silver.t`, `conformed.t`, `ops.t`, `bronze.<job>.t` or `gold.<job>.t`.
TABLE = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){1,2}")
NAME = re.compile(r"[a-z][a-z0-9_]*")
RUN_ID = re.compile(r"[A-Za-z0-9_.-]{1,64}")


class VersionTooOld(RuntimeError):
    """The installed platform is older than the minimum the staging deploy stored."""


def _attrs(value) -> dict[str, str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


def staging_graph(query: Query, domain: str) -> Graph:
    """The graph the last staging deploy wrote to `ops.context_nodes` and `ops.context_edges`."""
    ops = ops_names("staging", domain)
    nodes = query(f"SELECT id, kind, name, attrs FROM {ops.table('context_nodes')}")
    edges = query(f"SELECT src, dst, kind FROM {ops.table('context_edges')}")
    return Graph(
        [Node(r["id"], r["kind"], r["name"], _attrs(r["attrs"])) for r in nodes],
        [Edge(r["src"], r["dst"], r["kind"]) for r in edges],
    )


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def check_version(query: Query, installed: str, domain: str) -> None:
    """Raise `VersionTooOld` when staging asks for a newer platform than `installed`. A table
    that cannot be read (not built yet) sets no minimum."""
    try:
        rows = query(
            f"SELECT text FROM {ops_names('staging', domain).table('context_rules')} "
            "WHERE id = 'min_version'"
        )
    except QueryError:  # no minimum is known; the server still starts
        return
    if rows and _numbers(installed) < _numbers(rows[0]["text"]):
        raise VersionTooOld(
            f"This server is version {installed} and staging asks for {rows[0]['text']} or "
            "newer. Update it: `git pull`, then start it again with `uv run --extra context "
            "lakehouse-context`."
        )


class _Blank(dict):
    def __missing__(self, key: str) -> str:
        return ""


def _line(sql_rows: list[dict], pattern: str) -> list[str]:
    """One line per row; a NULL or missing column prints as nothing."""
    return [pattern.format_map(_Blank({k: v or "" for k, v in row.items()})) for row in sql_rows]


def describe(
    query: Query, get_graph: Callable[[], Graph | None], name: str, env: str, domain: str
) -> str:
    """Columns, comments and row count from the environment's catalog, and the owner, writers
    and readers from the graph."""
    if not TABLE.fullmatch(name):
        return "Give the table id, for example silver.items or gold.<job>.<table>."
    if env not in ENVS:
        return f"env must be one of {', '.join(ENVS)}."
    try:
        full = resolve(env, domain, name)
    except ValueError as error:
        return str(error)
    catalog, schema, table = full.split(".")
    columns = query(
        "SELECT column_name, data_type, comment "
        f"FROM {catalog}.information_schema.columns "
        f"WHERE table_schema = '{schema}' AND table_name = '{table}' ORDER BY ordinal_position"
    )
    if not columns:
        return f"{name} does not exist in {catalog} (or you may not read it)."
    count = query(f"SELECT count(*) AS n FROM {full}")[0]["n"]
    head = f"{name} in {env}: {count} rows."
    if (graph := get_graph()) is not None:
        owner = next((n.attrs.get("owner") for n in graph.nodes if n.id == f"table:{name}"), None)
        readers = sorted(
            {
                e.src.split("/")[0].removeprefix("step:")
                for e in graph.edges
                if e.kind == "READS" and e.dst == f"table:{name}"
            }
        )
        head += f" owner: {owner or 'not in the graph'}; read by: {', '.join(readers) or 'nobody'}."
    lines = [
        f"{c['column_name']} {c['data_type']}: {c['comment'] or ''}".rstrip(": ") for c in columns
    ]
    return clip(head + "\ncolumns:\n" + "\n".join(f"- {line[:90]}" for line in lines))


def status(
    query: Query, get_graph: Callable[[], Graph | None], job: str, env: str, domain: str
) -> str:
    """The latest runs and failed quality rules of a job's tables."""
    if not NAME.fullmatch(job):
        return "Give the job name, for example fuel_prices."
    if env not in ENVS:
        return f"env must be one of {', '.join(ENVS)}."
    ops, graph = ops_names(env, domain), get_graph()
    tables = sorted(
        n.name.split(".")[1]
        for n in (graph.nodes if graph else [])
        if n.kind == "table" and n.attrs.get("owner") == job
    )
    tables = [t for t in tables if NAME.fullmatch(t)]
    match = " OR ".join(f"task_name LIKE '%{n}%'" for n in [job, *tables])
    runs = query(
        "SELECT task_name, status, rows_out, finished_ts "
        f"FROM {ops.table('pipeline_runs')} WHERE {match} ORDER BY finished_ts DESC LIMIT 6"
    )
    quoted = ", ".join(f"'{t}'" for t in tables) or "''"
    rules = query(
        "SELECT table_name, rule_name, rows_failed, checked_ts "
        f"FROM {ops.table('dq_results')} WHERE NOT passed AND table_name IN ({quoted}) "
        "ORDER BY checked_ts DESC LIMIT 5"
    )
    out = [f"Job {job} in {env}. Runs of tasks named like the job or its tables, newest first:"]
    out += _line(runs, "- {status} {task_name}, {rows_out} rows, {finished_ts}") or ["- none found"]
    out += ["Failed quality rules:"]
    out += _line(rules, "- {table_name}.{rule_name}: {rows_failed} rows, {checked_ts}") or [
        "- none"
    ]
    return clip("\n".join(out))


def failure(query: Query, run_id: str, env: str, domain: str) -> str:
    """What one run recorded: failed tasks, failed quality rules and quarantined rows."""
    if not RUN_ID.fullmatch(run_id):
        return "Give the run id as it appears in ops.pipeline_runs, for example 12345."
    if env not in ENVS:
        return f"env must be one of {', '.join(ENVS)}."
    ops = ops_names(env, domain)
    runs = query(
        "SELECT task_name, status, rows_out, run_id "
        f"FROM {ops.table('pipeline_runs')} WHERE run_id = '{run_id}' AND status = 'failed'"
    )
    rules = query(
        "SELECT table_name, rule_name, rows_failed "
        f"FROM {ops.table('dq_results')} WHERE run_id = '{run_id}' AND NOT passed LIMIT 10"
    )
    held = query(
        "SELECT source_table, rule_name, count(*) AS n "
        f"FROM {ops.table('quarantine')} WHERE run_id = '{run_id}' GROUP BY 1, 2 LIMIT 10"
    )
    out = [f"Run {run_id} in {env}. Failed tasks:"]
    out += _line(runs, "- {status} {task_name}") or ["- none recorded"]
    out += ["Failed quality rules:"]
    out += _line(rules, "- {table_name}.{rule_name}: {rows_failed} rows") or ["- none"]
    out += ["Quarantined rows:"]
    out += _line(held, "- {source_table}.{rule_name}: {n} rows") or ["- none"]
    return clip("\n".join(out))

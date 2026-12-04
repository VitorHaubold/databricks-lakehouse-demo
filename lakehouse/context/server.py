import argparse
import logging
import os
import sys
from collections.abc import Callable
from functools import wraps
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as installed_version
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from lakehouse.context import answers, bridge, calls
from lakehouse.context.graph import Graph, build_graph, merge
from lakehouse.context.live import (
    VersionTooOld,
    check_version,
    describe,
    failure,
    staging_graph,
    status,
)
from lakehouse.context.text import clip
from lakehouse.context.warehouse import NoLogin, QueryError, connect
from lakehouse.validate import read_job_files

log = logging.getLogger(__name__)

Query = Callable[[str], list[dict]]
ALL_INTERFACES = "0.0.0.0"  # the App's container is reached through the Databricks proxy


def _one_line(text: str) -> str:
    return " ".join(text.split())[:300]


def load_graph(query: Query | None, jobs_dir: Path | None, domain: str) -> Graph | None:
    """The staging graph (when there is a login and the tables exist) with the working copy's
    jobs merged over it; None when there is neither."""
    base = None
    if query is not None:
        try:
            base = staging_graph(query, domain)
        except QueryError as error:
            log.warning("No staging graph: %s", _one_line(str(error)))
    local = build_graph(read_job_files(jobs_dir)) if jobs_dir else None
    if local is not None and not any(n.kind == "job" for n in local.nodes):
        local = None
    if base is None or not base.nodes:
        return local
    return merge(base, local) if local else base


def needs_sql(query: Query | None):
    """A decorator for a tool that needs SQL: one line without a login, one line when the query
    fails."""

    def decorate(function):
        @wraps(function)
        def tool(*args, **kwargs):
            if query is None:
                return answers.NEEDS_LOGIN
            try:
                return function(*args, **kwargs)
            except QueryError as error:
                return f"The query failed: {_one_line(str(error))}"

        return tool

    return decorate


def _add_offline_tools(
    server: MCPServer, logged_in: bool, graph: Callable[[], Graph | None], domain: str
):
    """The tools that answer from the rules and the graph, with or without a login."""

    @server.tool()
    def start_here() -> str:
        """The short map: the repo, the rule topics, which tool answers what. Call it first."""
        return answers.start_here(logged_in, graph())

    @server.tool()
    def get_rules(topic: str) -> str:
        """The rules of one topic with ids and fixes; an unknown topic lists the topics."""
        return answers.get_rules(topic)

    @server.tool()
    def lineage(name: str) -> str:
        """Who writes schema.table, what it is built from, who reads it and who waits for it."""
        return answers.lineage(graph, name)

    @server.tool()
    def job_info(name: str) -> str:
        """The steps, trigger, owned tables and reads of one job."""
        return answers.job_info(graph, name)

    @server.tool()
    def scaffold_job(name: str, kind: str) -> dict[str, str]:
        """The files of a new job folder, correct by construction: kind is source or gold."""
        return answers.scaffold_job(graph, name, kind, domain)

    @server.tool(name="validate")
    def validate_files(files: dict[str, str]) -> str:
        """Check files ({repo path: text}, such as jobs/x/01_a.sql) against every rule."""
        return answers.check_files(files, domain)


def _add_live_tools(
    server: MCPServer, query: Query | None, graph: Callable[[], Graph | None], domain: str
):
    """The tools that read the warehouse: one line telling how to log in when `query` is None."""
    sql = needs_sql(query)

    @server.tool()
    @sql
    def describe_table(name: str, env: str = "staging") -> str:
        """Columns, types, comments, owner, readers and row count of schema.table in env."""
        return describe(query, graph, name, env, domain)

    @server.tool()
    @sql
    def job_status(name: str, env: str = "staging") -> str:
        """The latest runs and failed quality rules of one job in env."""
        return status(query, graph, name, env, domain)

    @server.tool()
    @sql
    def explain_failure(run_id: str, env: str = "staging") -> str:
        """Failed tasks, failed quality rules and quarantined rows of one run id in env."""
        return failure(query, run_id, env, domain)


def build_server(
    query: Query | None,
    jobs_dir: Path | None,
    domain: str,
    version: str | None = None,
    record: calls.Record | None = None,
) -> MCPServer:
    """The context server for `domain` (its catalogs are `<env>_<domain>`). `query` runs SQL as
    the engineer, or is None when there is no login; `jobs_dir` is the working copy's `jobs/`
    folder, merged over the staging graph so a job that is only on disk shows up. `record`, when
    given, is called after every tool call with the caller's email, the tool, the failed rule ids
    and whether it succeeded (the App's call log).
    Raises `VersionTooOld` when staging asks for a newer platform."""
    if query is not None:
        check_version(query, version or _installed(), domain)
    server = MCPServer(
        "lakehouse-context",
        instructions="Call start_here first.",
        middleware=[calls.middleware(record, domain)] if record else None,
    )

    def graph() -> Graph | None:
        return load_graph(query, jobs_dir, domain)

    _add_offline_tools(server, query is not None, graph, domain)
    _add_live_tools(server, query, graph, domain)
    return server


def _installed() -> str:
    try:
        return installed_version("lakehouse-platform")
    except PackageNotFoundError:
        return "0"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lakehouse-context", description="Context for agents.")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--host", default=ALL_INTERFACES)
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("DATABRICKS_APP_PORT", "8000"))
    )
    parser.add_argument("--profile", default=os.environ.get("DATABRICKS_CONFIG_PROFILE"))
    parser.add_argument("--warehouse-id", default=os.environ.get("DATABRICKS_WAREHOUSE_ID"))
    parser.add_argument(
        "--domain",
        default=os.environ.get("LAKEHOUSE_DOMAIN"),
        help="The catalog name without the environment: staging is <env>_<domain> "
        "(default: LAKEHOUSE_DOMAIN)",
    )
    parser.add_argument("--bridge", metavar="URL", help="Forward to the context App at URL")
    return parser


def main(argv: list[str] | None = None) -> int:
    """`lakehouse-context`: serve the tools over stdio (default) or HTTP, or with `--bridge URL`
    forward them to the context App. It reads the Databricks profile and warehouse from the
    options or `DATABRICKS_CONFIG_PROFILE` and `DATABRICKS_WAREHOUSE_ID`; without a profile it
    uses the SDK's default login (in the App, its own service principal). Without a login it
    still starts, with the offline tools. `--domain` (default `LAKEHOUSE_DOMAIN`) is required:
    without it the command exits 2 and says so, except with `--bridge`, which needs none. In HTTP
    mode it binds `--host` (all interfaces) and `--port` (`DATABRICKS_APP_PORT`, default 8000) and
    logs every call to `ops.context_calls`."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.bridge:  # the App holds the domain; the bridge forwards and needs none
        return bridge.main(args.bridge, args.profile)
    if not args.domain:
        parser.error("a domain is required: pass --domain or set LAKEHOUSE_DOMAIN")
    try:
        query = connect(args.profile, args.warehouse_id)
    except NoLogin as error:
        log.warning("Starting without a Databricks login: %s", _one_line(str(error)))
        query = None
    jobs = Path.cwd() / "jobs"
    http = args.transport == "http"
    try:
        server = build_server(
            query,
            jobs if jobs.is_dir() else None,
            args.domain,
            record=calls.recorder(query, args.domain) if http and query else None,
        )
    except VersionTooOld as error:
        print(clip(str(error)), file=sys.stderr)
        return 1
    if http:
        server.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        server.run(transport="stdio")
    return 0

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from lakehouse.context import build_graph
from lakehouse.context.server import VersionTooOld, build_server
from lakehouse.context.warehouse import QueryError
from lakehouse.validate import TOPICS, validate

SETTINGS = "description: A test job\n"
SQL_TABLE = (
    "USE IDENTIFIER(:catalog || '.{schema}');\n"
    "CREATE TABLE IF NOT EXISTS {table} (a INT COMMENT 'x') USING DELTA;\n"
)
SQL_READER = SQL_TABLE + "INSERT OVERWRITE {table} SELECT a FROM silver.items;\n"

# The staging graph holds the job `fuel` (owns silver.items) and `marts` (reads it).
STAGING = {
    **{
        "jobs/fuel/settings.yml": SETTINGS,
        "jobs/fuel/01_items.sql": SQL_TABLE.format(schema="silver", table="items"),
        "jobs/marts/settings.yml": SETTINGS + "run_after:\n  - silver.items\n",
        "jobs/marts/01_fact.sql": SQL_READER.format(schema="gold", table="fact_x"),
    }
}


def graph_rows():
    """The `context_nodes` and `context_edges` rows as the SQL API returns them: all text."""
    graph = build_graph(STAGING)
    nodes = [
        {"id": n.id, "kind": n.kind, "name": n.name, "attrs": json.dumps(n.attrs)}
        for n in graph.nodes
    ]
    return nodes, [{"src": e.src, "dst": e.dst, "kind": e.kind} for e in graph.edges]


def fake_query(min_version="0.0.1", log=None):
    """Canned answers for the SQL the server sends; it stands in for the Databricks API."""
    nodes, edges = graph_rows()
    columns = [
        {"column_name": "a", "data_type": "int", "comment": "The a column"},
        {"column_name": "b", "data_type": "string", "comment": None},
    ]

    answers = [
        ("context_nodes", nodes),
        ("context_edges", edges),
        ("min_version", [{"text": min_version}]),
        ("information_schema.columns", columns),
        ("count(*)", [{"n": "42"}]),
        ("pipeline_runs", [{"task_name": "items", "status": "failed", "run_id": "7"}]),
        ("dq_results", [{"table_name": "items", "rule_name": "a_not_null", "rows_failed": "3"}]),
    ]

    def query(sql):
        if log is not None:
            log.append(sql)
        return next((rows for needle, rows in answers if needle in sql), [])

    return query


def working_copy(tmp_path):
    """A working copy with a job that is not in staging yet."""
    folder = tmp_path / "jobs" / "fuel_prices"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(SETTINGS)
    (folder / "01_prices.sql").write_text(SQL_READER.format(schema="gold", table="prices"))
    return tmp_path / "jobs"


def ask(server, tool, **arguments):
    result = asyncio.run(server.call_tool(tool, arguments))
    if result.structured_content is not None and "result" not in result.structured_content:
        return result.structured_content
    return result.content[0].text


def size(answer):
    if isinstance(answer, dict):
        return sum(len(key) + len(text) for key, text in answer.items())
    return len(answer)


def test_start_here_lists_every_tool_and_topic():
    server = build_server(fake_query(), None, "acme")
    answer = ask(server, "start_here")

    tools = {tool.name for tool in asyncio.run(server.list_tools())}
    assert tools == {
        "start_here",
        "get_rules",
        "describe_table",
        "lineage",
        "job_info",
        "scaffold_job",
        "validate",
        "job_status",
        "explain_failure",
    }
    assert all(name in answer for name in tools)
    assert all(topic in answer for topic in TOPICS)


def test_get_rules_returns_rule_ids():
    server = build_server(None, None, "acme")

    answer = ask(server, "get_rules", topic="settings")

    assert "[step.name]" in answer
    assert "Fix:" in answer
    assert "notebook.linear" not in answer
    assert "Topics:" in ask(server, "get_rules", topic="nonsense")


def test_describe_table_includes_owner_and_columns():
    server = build_server(fake_query(), None, "acme")

    answer = ask(server, "describe_table", name="silver.items", env="staging")

    assert "owner: fuel" in answer
    assert "read by: marts" in answer
    assert "a int: The a column" in answer
    assert "b string" in answer
    assert "42" in answer


def test_table_names_are_checked_before_any_sql_is_built():
    sent = []
    server = build_server(fake_query(log=sent), None, "acme")
    sent.clear()

    for name, env in (("silver.items; DROP TABLE x", "staging"), ("silver.items", "x' OR 1=1")):
        answer = ask(server, "describe_table", name=name, env=env)
        assert "schema.table" in answer or "env" in answer
    assert ask(server, "lineage", name="silver.items'--").startswith("Give")
    assert sent == []


def test_lineage_includes_a_job_from_the_working_copy(tmp_path):
    server = build_server(fake_query(), working_copy(tmp_path), "acme")

    answer = ask(server, "lineage", name="silver.items")

    assert "owned by job fuel" in answer
    assert "marts/01_fact" in answer
    assert "fuel_prices/01_prices" in answer
    assert "gold.prices" in answer


def test_lineage_leaves_ops_tables_out_of_built_from(tmp_path):
    job = tmp_path / "jobs" / "marts"
    job.mkdir(parents=True)
    (job / "settings.yml").write_text(SETTINGS)
    (job / "01_fact.sql").write_text(
        SQL_READER.format(schema="gold", table="fact_x")
        + "SELECT rows_failed FROM ops.dq_results;\n"
    )
    server = build_server(None, tmp_path / "jobs", "acme")

    answer = ask(server, "lineage", name="gold.fact_x")

    assert "Built from: silver.items." in answer
    assert "ops.dq_results" not in answer


def test_job_info_lists_steps_and_tables(tmp_path):
    server = build_server(fake_query(), working_copy(tmp_path), "acme")

    staging_job = ask(server, "job_info", name="marts")
    local_job = ask(server, "job_info", name="fuel_prices")

    assert "01_fact.sql" in staging_job
    assert "runs after silver.items" in staging_job
    assert "owns gold.prices" in local_job
    assert "reads silver.items" in local_job


def test_validate_reports_rule_text_and_fix():
    server = build_server(None, None, "acme")
    files = {"jobs/x/settings.yml": SETTINGS, "jobs/x/1_bad.sql": "SELECT 1"}

    answer = ask(server, "validate", files=files)

    assert "[step.name]" in answer
    assert "jobs/x/1_bad.sql" in answer
    assert "Rename it" in answer
    clean = {"jobs/x/settings.yml": SETTINGS, "jobs/x/01_a.sql": "SELECT 1"}
    good = ask(server, "validate", files=clean)
    assert good.startswith("No violations")
    assert ask(server, "validate", files={"README.md": "x"}).startswith("No file")


@pytest.mark.parametrize("kind", ["source", "gold"])
def test_scaffold_job_output_validates_clean(kind):
    server = build_server(None, None, "acme")

    files = ask(server, "scaffold_job", name="fuel_prices", kind=kind)

    assert validate(files, "acme") == []
    assert all(path.startswith("jobs/fuel_prices/") for path in files)
    assert "jobs/fuel_prices/settings.yml" in files
    assert ("landing_volume" in files["jobs/fuel_prices/settings.yml"]) == (kind == "source")


def test_scaffold_job_refuses_a_bad_name_or_an_existing_job(tmp_path):
    server = build_server(None, working_copy(tmp_path), "acme")

    assert "error" in ask(server, "scaffold_job", name="Bad Name", kind="gold")
    assert "error" in ask(server, "scaffold_job", name="fuel_prices", kind="gold")
    assert "error" in ask(server, "scaffold_job", name="new_job", kind="silver")


def test_without_login_data_tools_say_how_to_log_in(tmp_path):
    server = build_server(None, working_copy(tmp_path), "acme")

    for tool, arguments in (
        ("describe_table", {"name": "silver.items"}),
        ("job_status", {"name": "fuel_prices"}),
        ("explain_failure", {"run_id": "7"}),
    ):
        answer = ask(server, tool, **arguments)
        assert "databricks auth login" in answer
        assert "\n" not in answer
    assert "databricks auth login" in ask(server, "start_here")
    # What the working copy can answer still works.
    assert "01_prices.sql" in ask(server, "job_info", name="fuel_prices")
    assert "gold.prices" in ask(server, "lineage", name="gold.prices")
    assert "jobs/" in ask(build_server(None, None, "acme"), "lineage", name="gold.prices")


def test_job_status_and_failures_come_from_the_ops_tables():
    server = build_server(fake_query(), None, "acme")

    status = ask(server, "job_status", name="fuel")
    failure = ask(server, "explain_failure", run_id="7")

    assert "failed items" in status
    assert "a_not_null" in status
    assert "failed items" in failure
    assert "a_not_null" in failure


def test_a_failing_query_is_one_line_not_a_crash():
    def broken(sql):
        raise QueryError("TABLE_OR_VIEW_NOT_FOUND\nsecond line")

    server = build_server(lambda sql: [] if "min_version" in sql else broken(sql), None, "acme")

    answer = ask(server, "describe_table", name="silver.items")

    assert "TABLE_OR_VIEW_NOT_FOUND" in answer
    assert "\n" not in answer


def test_older_than_min_version_refuses_to_start():
    with pytest.raises(VersionTooOld, match=r"9\.0\.0"):
        build_server(fake_query(min_version="9.0.0"), None, "acme", version="0.1.0")
    build_server(fake_query(min_version="0.1.0"), None, "acme", version="0.1.0")


def test_every_tool_answer_is_under_2000_characters(tmp_path):
    server = build_server(fake_query(), working_copy(tmp_path), "acme")
    calls = [
        ("start_here", {}),
        *[("get_rules", {"topic": topic}) for topic in TOPICS],
        ("describe_table", {"name": "silver.items"}),
        ("lineage", {"name": "silver.items"}),
        ("job_info", {"name": "marts"}),
        ("scaffold_job", {"name": "fuel_prices2", "kind": "source"}),
        ("scaffold_job", {"name": "fuel_prices2", "kind": "gold"}),
        ("validate", {"files": {f"jobs/x/{n}_a.sql": "x" for n in range(30)}}),
        ("job_status", {"name": "fuel"}),
        ("explain_failure", {"run_id": "7"}),
    ]
    for tool, arguments in calls:
        assert size(ask(server, tool, **arguments)) < 2000, tool


def test_the_server_imports_without_pyspark():
    code = (
        "import sys; sys.modules['pyspark'] = None\n"
        "import lakehouse.context.server, lakehouse.validate\n"
        "print('ok')"
    )
    root = Path(__file__).resolve().parents[3]
    run = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=root, check=False
    )
    assert run.stdout.strip() == "ok", run.stderr

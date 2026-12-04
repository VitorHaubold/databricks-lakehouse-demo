"""The context server in HTTP mode, as the Databricks App runs it."""

import asyncio
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from lakehouse.context import calls, warehouse
from lakehouse.context.server import build_server

ROOT = Path(__file__).resolve().parents[3]
SECRET = "SECRET-FILE-CONTENT"


class Statements:
    """Stands in for the SQL warehouse (the Databricks API): it keeps every statement it gets and
    can fail the INSERT into the call log."""

    def __init__(self, fail_insert=False):
        self.sql: list[str] = []
        self.fail_insert = fail_insert
        self.inserted = threading.Event()

    def __call__(self, sql):
        self.sql.append(sql)
        if sql.startswith("INSERT"):
            self.inserted.set()
            if self.fail_insert:
                raise RuntimeError("TABLE_OR_VIEW_NOT_FOUND: ops.context_calls")
        return []

    def inserts(self):
        return [s for s in self.sql if s.startswith("INSERT")]

    def wait_for(self, count, seconds=10):
        deadline = time.monotonic() + seconds
        while len(self.inserts()) < count and time.monotonic() < deadline:
            time.sleep(0.02)
        return self.inserts()


def call(url, tool, arguments=None, email="ana@example.com"):
    """One tool call over HTTP, with the header the App proxy adds."""

    async def run():
        headers = {"x-forwarded-email": email} if email else {}
        async with (
            create_mcp_http_client(headers=headers) as http,
            streamable_http_client(url, http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as session,
        ):
            await session.initialize()
            return await session.call_tool(tool, arguments or {})

    return asyncio.run(run())


def app(statements):
    return build_server(statements, None, "acme", record=calls.recorder(statements, "acme"))


def test_app_logs_each_call_without_argument_values(serve):
    statements = Statements()
    url = serve(app(statements))
    bad = {f"jobs/x/{SECRET}.sql": SECRET, "jobs/x/settings.yml": "description: x\n"}

    assert not call(url, "validate", {"files": bad}).is_error
    assert not call(url, "start_here").is_error
    rows = statements.wait_for(2)

    assert len(rows) == 2
    validate_row = next(r for r in rows if "'validate'" in r)
    assert "ops.context_calls" in validate_row and "staging_acme" in validate_row
    assert "'ana@example.com'" in validate_row
    assert "'step.name'" in validate_row and validate_row.endswith("true)")
    assert not any(SECRET in sql for sql in statements.sql)
    assert any("'start_here', '', true)" in r for r in rows)


def test_app_logs_a_failed_call_as_not_ok(serve):
    statements = Statements()
    url = serve(app(statements))

    assert call(url, "no_such_tool").is_error
    assert call(url, "lineage", {"name": "not a table"}).is_error is False  # answered, not failed
    rows = statements.wait_for(2)

    assert any("'no_such_tool', '', false)" in r for r in rows)
    assert any("'lineage', '', true)" in r for r in rows)


def test_a_failing_log_write_does_not_fail_the_call(serve):
    statements = Statements(fail_insert=True)
    url = serve(app(statements))

    result = call(url, "start_here")
    assert statements.inserted.wait(10)

    assert not result.is_error
    assert "start_here is this map" in result.content[0].text


def test_a_hostile_header_cannot_reach_sql(serve):
    statements = Statements()
    url = serve(app(statements))

    call(url, "start_here", email="x'); DROP TABLE ops.pipeline_runs; --@evil.com")
    (row,) = statements.wait_for(1)

    assert "DROP" not in row
    assert "VALUES (current_timestamp(), '', 'start_here', '', true)" in row


def test_without_the_app_nothing_is_logged(serve):
    statements = Statements()
    url = serve(build_server(statements, None, "acme"))

    call(url, "start_here")

    assert statements.inserts() == []


def test_connect_uses_the_default_login_and_the_warehouse_from_the_environment(monkeypatch):
    made, asked = [], []

    class Client:
        def __init__(self, **kwargs):
            made.append(kwargs)
            self.current_user = SimpleNamespace(me=lambda: None)
            self.statement_execution = SimpleNamespace(execute_statement=self.execute)

        def execute(self, **kwargs):
            asked.append(kwargs)
            state = SimpleNamespace(value="SUCCEEDED")
            columns = [SimpleNamespace(name="n")]
            return SimpleNamespace(
                status=SimpleNamespace(state=state),
                manifest=SimpleNamespace(schema=SimpleNamespace(columns=columns)),
                result=SimpleNamespace(data_array=[["1"]]),
            )

    monkeypatch.setattr(warehouse, "WorkspaceClient", Client)

    assert warehouse.connect(None, "wh-from-env")("SELECT 1 AS n") == [{"n": "1"}]
    warehouse.connect("laptop", "wh-2")

    assert made == [{}, {"profile": "laptop"}]  # no profile: the SDK's default login (the App's SP)
    assert asked[0]["warehouse_id"] == "wh-from-env"


def test_http_mode_binds_the_app_port_on_every_interface(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("DATABRICKS_")}
    env |= {"DATABRICKS_APP_PORT": str(port), "HOME": str(tmp_path), "PYTHONPATH": str(ROOT)}
    code = "import sys; from lakehouse.context.server import main; sys.exit(main(sys.argv[1:]))"
    process = subprocess.Popen(
        [sys.executable, "-c", code, "--transport", "http", "--domain", "acme"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 30
        answer = None
        while answer is None and time.monotonic() < deadline and process.poll() is None:
            try:
                answer = call(f"http://127.0.0.1:{port}/mcp", "start_here", email="")
            except Exception:
                time.sleep(0.3)
    finally:
        process.terminate()
        stderr = process.communicate(timeout=20)[1].decode()
    assert answer is not None, stderr
    assert "start_here is this map" in answer.content[0].text


def test_the_log_row_holds_only_values_that_match_their_pattern():
    sql = calls.insert_sql("acme", "a@b.co", "x'); DROP", ["notebook.linear", "bad id'; --"], True)

    assert sql.count("'") == 6  # three quoted values: nothing from the input closed a quote
    assert "'unknown'" in sql and "notebook.linear" in sql and "bad id" not in sql

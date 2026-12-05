import asyncio

import pytest

from lakehouse.context.server import build_server, main


def test_describe_table_queries_the_layer_catalog_of_the_env():
    sent = []

    def query(sql):
        sent.append(sql)
        if "context_nodes" in sql or "context_edges" in sql:
            return []
        return [{"column_name": "a", "data_type": "int", "comment": None, "n": 1, "text": "0"}]

    server = build_server(query, None, "acme")
    sent.clear()
    asyncio.run(server.call_tool("describe_table", {"name": "silver.items", "env": "prod"}))

    assert any("FROM prod_silver.information_schema.columns" in sql for sql in sent)


def test_the_server_needs_a_domain(monkeypatch, capsys):
    monkeypatch.delenv("LAKEHOUSE_DOMAIN", raising=False)
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code != 0
    assert "--domain" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv", [["--bridge", "https://x.databricksapps.com"], ["--transport", "http"]]
)
def test_server_has_no_remote_modes(argv):
    with pytest.raises(SystemExit) as exit_info:
        main(["--domain", "acme", *argv])
    assert exit_info.value.code == 2


def test_describe_table_uses_layer_namespace():
    sent = []

    def query(sql):
        sent.append(sql)
        if "context_nodes" in sql or "context_edges" in sql:
            return []
        return [{"column_name": "a", "data_type": "int", "comment": None, "n": 1, "text": "0"}]

    server = build_server(query, None, "acme")
    sent.clear()
    for name in ("silver.items", "gold.marts.fact_x"):
        asyncio.run(server.call_tool("describe_table", {"name": name}))

    assert any("staging_silver.acme.items" in sql for sql in sent)
    assert any("staging_gold.marts.fact_x" in sql for sql in sent)

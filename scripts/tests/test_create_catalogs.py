import json

import create_catalogs


def succeeded(argv):
    return json.dumps({"status": {"state": "SUCCEEDED"}})


def test_create_catalogs_makes_twelve(monkeypatch, capsys):
    calls = []

    def run(argv):
        calls.append(argv)
        return succeeded(argv)

    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    assert create_catalogs.main([], run=run) == 0
    statements = [json.loads(argv[-1])["statement"] for argv in calls]
    names = [sql.split()[5] for sql in statements]
    assert names == [
        f"{env}_{layer}"
        for env in ("dev", "staging", "prod")
        for layer in ("bronze", "silver", "gold", "ops")
    ]
    assert all(sql.startswith("CREATE CATALOG IF NOT EXISTS ") for sql in statements)
    assert "Gold layer, prod environment" in statements[-2]
    assert {json.loads(argv[-1])["warehouse_id"] for argv in calls} == {"wh123"}
    assert calls[0][:4] == ["databricks", "api", "post", "/api/2.0/sql/statements"]
    assert "prod_ops: SUCCEEDED" in capsys.readouterr().out


def test_main_stops_on_failed_statement(monkeypatch, capsys):
    def run(argv):
        failed = {"state": "FAILED", "error": {"message": "PERMISSION_DENIED"}}
        return json.dumps({"status": failed})

    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    assert create_catalogs.main([], run=run) == 1
    assert "PERMISSION_DENIED" in capsys.readouterr().err


def test_main_needs_warehouse_id(monkeypatch):
    monkeypatch.delenv("DATABRICKS_WAREHOUSE_ID", raising=False)
    assert create_catalogs.main([], run=succeeded) == 1

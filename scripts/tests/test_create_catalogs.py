import json

import create_catalogs


def succeeded(argv):
    return json.dumps({"status": {"state": "SUCCEEDED"}})


def test_statement_creates_if_missing_with_comment():
    sql = create_catalogs.statement("prod", "supply_chain")
    assert sql.startswith("CREATE CATALOG IF NOT EXISTS prod_supply_chain COMMENT '")
    assert "Supply chain domain, prod environment" in sql


def test_main_creates_three_catalogs_on_the_warehouse(monkeypatch, capsys):
    calls = []

    def run(argv):
        calls.append(argv)
        return succeeded(argv)

    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    monkeypatch.setenv("TF_VAR_domain", "supply_chain")
    assert create_catalogs.main([], run=run) == 0
    bodies = [json.loads(argv[-1]) for argv in calls]
    assert [b["statement"].split()[5] for b in bodies] == [
        "dev_supply_chain",
        "staging_supply_chain",
        "prod_supply_chain",
    ]
    assert {b["warehouse_id"] for b in bodies} == {"wh123"}
    assert calls[0][:4] == ["databricks", "api", "post", "/api/2.0/sql/statements"]
    assert "prod_supply_chain: SUCCEEDED" in capsys.readouterr().out


def test_main_stops_on_failed_statement(monkeypatch, capsys):
    def run(argv):
        failed = {"state": "FAILED", "error": {"message": "PERMISSION_DENIED"}}
        return json.dumps({"status": failed})

    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    monkeypatch.setenv("TF_VAR_domain", "supply_chain")
    assert create_catalogs.main([], run=run) == 1
    assert "PERMISSION_DENIED" in capsys.readouterr().err


def test_main_needs_warehouse_id(monkeypatch):
    monkeypatch.delenv("DATABRICKS_WAREHOUSE_ID", raising=False)
    monkeypatch.setenv("TF_VAR_domain", "supply_chain")
    assert create_catalogs.main([], run=succeeded) == 1


def test_main_takes_the_domain_from_the_flag(monkeypatch, capsys):
    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    monkeypatch.delenv("TF_VAR_domain", raising=False)
    assert create_catalogs.main(["--domain", "retail"], run=succeeded) == 0
    assert "dev_retail: SUCCEEDED" in capsys.readouterr().out


def test_main_needs_a_domain(monkeypatch, capsys):
    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "wh123")
    monkeypatch.delenv("TF_VAR_domain", raising=False)
    assert create_catalogs.main([], run=succeeded) == 1
    assert "TF_VAR_domain" in capsys.readouterr().err

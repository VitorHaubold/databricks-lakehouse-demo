import json

import pytest

import jobs
from lakehouse.tasks import DECLARED, TASKS, discover


def _notebook(path, *cells):
    code = [{"cell_type": "code", "id": str(i), "source": [c]} for i, c in enumerate(cells)]
    path.write_text(json.dumps({"cells": code}))


def _make_job(root, name, sql="", contract=None):
    """A job folder with one SQL step; like the real ones, it has no `__init__.py`."""
    (root / name).mkdir()
    (root / name / "01_tables.sql").write_text(sql)
    if contract is not None:
        (root / name / "contract.json").write_text(json.dumps(contract))


@pytest.fixture
def extra_jobs(tmp_path, monkeypatch):
    """Put a folder on the `jobs` path, so job folders created in it are found like real ones."""
    monkeypatch.setattr(jobs, "__path__", [*jobs.__path__, str(tmp_path)])
    return tmp_path


def test_a_job_folder_is_discovered_and_owns_its_tables(extra_jobs):
    _make_job(extra_jobs, "zz_job", "CREATE TABLE IF NOT EXISTS silver.zz (id INT);")
    _make_job(extra_jobs, "_hidden", "CREATE TABLE IF NOT EXISTS silver.hidden (id INT);")

    found = discover()

    assert found.declared["silver.zz"] == {"id": "int"}
    assert found.declared_by["silver.zz"] == "jobs.zz_job"
    assert found.declared_by["silver.sales_daily"] == "jobs.m5"
    assert "silver.hidden" not in found.declared


def test_a_sql_only_job_is_declared_with_the_schema_of_its_use_line(extra_jobs):
    _make_job(
        extra_jobs,
        "zz_sql",
        "USE IDENTIFIER(:catalog || '.zz_mart');\nCREATE TABLE IF NOT EXISTS facts (id INT);",
    )

    assert discover().declared["zz_mart.facts"] == {"id": "int"}


def test_a_notebook_step_declares_the_table_it_creates(extra_jobs):
    (extra_jobs / "zz_nb").mkdir()
    _notebook(
        extra_jobs / "zz_nb" / "01_bronze.ipynb",
        'target = f"{catalog}.bronze.zz_prices"\n',
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {target} (week DATE, price DOUBLE)")',
    )

    assert discover().declared["bronze.zz_prices"] == {"week": "date", "price": "double"}


def test_a_notebook_that_creates_a_table_without_a_target_line_fails(extra_jobs):
    (extra_jobs / "zz_bad").mkdir()
    _notebook(
        extra_jobs / "zz_bad" / "01_bronze.ipynb",
        'spark.sql("CREATE TABLE IF NOT EXISTS t (a INT)")',
    )

    with pytest.raises(ValueError, match=r"01_bronze\.ipynb names no"):
        discover()


def test_a_table_declared_by_two_jobs_names_both(extra_jobs):
    for name in ("zz_first", "zz_second"):
        _make_job(extra_jobs, name, "CREATE TABLE IF NOT EXISTS silver.twice (id INT);")

    with pytest.raises(ValueError, match=r"silver\.twice.*jobs\.zz_first.*jobs\.zz_second"):
        discover()


def test_a_job_may_publish_a_contract_and_two_jobs_cannot_share_a_table_in_it(extra_jobs):
    contract = {"zz.vw_latest": {"id": "INTEGER", "price": "DECIMAL(10,2)"}}
    _make_job(extra_jobs, "zz_first", contract=contract)

    assert discover().contract["zz.vw_latest"] == {"id": "int", "price": "decimal(10,2)"}
    assert discover().contract["stockout_risk.vw_stockout_risk_latest"]["p_stockout"] == "double"

    _make_job(extra_jobs, "zz_second", contract=contract)
    with pytest.raises(ValueError, match=r"zz\.vw_latest.*jobs\.zz_first.*jobs\.zz_second"):
        discover()


def test_the_wheel_tasks_are_dq_checks_and_context_graph():
    assert set(TASKS) == {"dq_checks", "context_graph"}
    assert "conformed.dim_store" in DECLARED  # declared by the job `conformed_dimensions`

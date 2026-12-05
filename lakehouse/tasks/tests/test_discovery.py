import json
from pathlib import Path

import pytest

from lakehouse.config import resolve
from lakehouse.tasks import discover, platform_declared

FIXTURE_JOBS = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "jobs"


def _notebook(path, *cells):
    code = [{"cell_type": "code", "id": str(i), "source": [c]} for i, c in enumerate(cells)]
    path.write_text(json.dumps({"cells": code}))


def _make_job(root, name, sql="", contract=None):
    """A job folder with one SQL step; like the real ones, it has no `__init__.py`."""
    (root / name).mkdir()
    (root / name / "01_tables.sql").write_text(sql)
    if contract is not None:
        (root / name / "contract.json").write_text(json.dumps(contract))


def _create(param, table):
    return f"CREATE TABLE IF NOT EXISTS IDENTIFIER(:{param} || '.{table}') (id INT);"


@pytest.fixture
def extra_jobs(tmp_path):
    """A jobs folder holding nothing yet."""
    return tmp_path


def test_a_job_folder_is_discovered_and_owns_its_tables(extra_jobs):
    _make_job(extra_jobs, "zz_job", _create("silver", "zz"))
    _make_job(extra_jobs, "_hidden", _create("silver", "hidden"))

    found = discover(extra_jobs, base=platform_declared())

    assert found.declared["silver.zz"] == {"id": "int"}
    assert found.declared_by["silver.zz"] == "jobs.zz_job"
    assert found.declared_by["ops.pipeline_runs"] == "the platform"
    assert "silver.hidden" not in found.declared


def test_a_sql_only_job_is_declared_under_the_ids_of_its_use_line(extra_jobs):
    _make_job(
        extra_jobs, "zz_mart", "USE IDENTIFIER(:gold);\nCREATE TABLE IF NOT EXISTS facts (id INT);"
    )

    assert discover(extra_jobs).declared["gold.zz_mart.facts"] == {"id": "int"}


def test_a_notebook_step_declares_the_table_it_creates(extra_jobs):
    (extra_jobs / "zz_nb").mkdir()
    _notebook(
        extra_jobs / "zz_nb" / "01_bronze.ipynb",
        'target = f"{bronze}.zz_prices"\n',
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {target} (week DATE, price DOUBLE)")',
    )

    assert discover(extra_jobs).declared["bronze.zz_nb.zz_prices"] == {
        "week": "date",
        "price": "double",
    }


def test_a_notebook_that_creates_a_table_without_a_parameter_fails(extra_jobs):
    (extra_jobs / "zz_bad").mkdir()
    _notebook(
        extra_jobs / "zz_bad" / "01_bronze.ipynb",
        'spark.sql("CREATE TABLE IF NOT EXISTS t (a INT)")',
    )

    with pytest.raises(ValueError, match=r"01_bronze\.ipynb"):
        discover(extra_jobs)


def test_a_table_declared_by_two_jobs_names_both(extra_jobs):
    for name in ("zz_first", "zz_second"):
        _make_job(extra_jobs, name, _create("silver", "twice"))

    with pytest.raises(ValueError, match=r"silver\.twice.*jobs\.zz_first.*jobs\.zz_second"):
        discover(extra_jobs)


def test_a_job_may_publish_a_contract_and_two_jobs_cannot_share_a_table_in_it(extra_jobs):
    contract = {"gold.zz.vw_latest": {"id": "INTEGER", "price": "DECIMAL(10,2)"}}
    _make_job(extra_jobs, "zz_first", contract=contract)

    assert discover(extra_jobs).contract["gold.zz.vw_latest"] == {
        "id": "int",
        "price": "decimal(10,2)",
    }

    _make_job(extra_jobs, "zz_second", contract=contract)
    with pytest.raises(ValueError, match=r"gold\.zz\.vw_latest.*jobs\.zz_first.*jobs\.zz_second"):
        discover(extra_jobs)


def test_a_contract_key_that_is_not_a_table_id_fails(extra_jobs):
    _make_job(extra_jobs, "zz_first", contract={"gold.vw": {"id": "INT"}})

    with pytest.raises(ValueError, match=r"zz_first.*gold\.vw"):
        discover(extra_jobs)


def test_every_discovered_id_resolves_to_a_full_name():
    found = discover(FIXTURE_JOBS, base=platform_declared())

    assert {"silver.dim_item", "gold.risk.fact_items"} <= set(found.declared)
    for table_id in [*found.declared, *found.contract]:
        assert resolve("dev", "acme", table_id).startswith("dev_")


def test_discover_fails_on_an_empty_jobs_dir(tmp_path):
    (tmp_path / "_generate").mkdir()  # not a job
    with pytest.raises(ValueError, match="no job folders under"):
        discover(tmp_path)
    with pytest.raises(ValueError, match="no job folders under"):
        discover(tmp_path / "missing")


def test_discover_reads_a_given_folder(tmp_path):
    _make_job(tmp_path, "only", _create("silver", "only"))

    found = discover(tmp_path)

    assert found.declared == {"silver.only": {"id": "int"}}
    assert found.declared_by == {"silver.only": "jobs.only"}

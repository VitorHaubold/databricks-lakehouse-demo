import importlib
import json
import sys
import textwrap

import pytest

import jobs
import sources
from lakehouse.tasks import DECLARED, TASKS, discover, discover_packages


def _make_source(root, name, tasks=(), sql=""):
    """A source package on disk with the given task names and an optional `sql/` file."""
    package = root / name
    (package / "sql").mkdir(parents=True)
    body = "".join(f'    "{task}": lambda ctx: 0,\n' for task in tasks)
    (package / "__init__.py").write_text(f"TASKS = {{\n{body}}}\n" if tasks else "")
    (package / "sql" / "01_tables.sql").write_text(textwrap.dedent(sql))


@pytest.fixture
def extra_sources(tmp_path, monkeypatch):
    """Put a folder on the `sources` path, so packages created in it are found like real ones."""
    monkeypatch.setattr(sources, "__path__", [*sources.__path__, str(tmp_path)])
    importlib.invalidate_caches()
    yield tmp_path
    for name in [n for n in sys.modules if n.startswith("sources.zz_")]:
        del sys.modules[name]


def test_the_repo_sources_and_marts_are_found_in_order():
    names = [package.__name__ for package in discover_packages()]

    sources_found = [n for n in names if n.startswith("sources.")]
    assert names == [*sorted(sources_found), "datamarts.stockout_risk"]
    assert {"sources.m5", "sources.open_meteo"} <= set(names)


def test_a_new_source_is_picked_up_without_editing_a_shared_file(extra_sources):
    _make_source(
        extra_sources,
        "zz_new_source",
        tasks=["ingest_new"],
        sql="""
            USE IDENTIFIER(:catalog || '.silver');
            CREATE TABLE IF NOT EXISTS new_thing (id STRING NOT NULL, amount DECIMAL(10,2));
        """,
    )

    found = discover()

    assert "ingest_new" in found.tasks
    assert found.declared["silver.new_thing"] == {"id": "string", "amount": "decimal(10,2)"}
    assert "silver.sales_daily" in found.declared  # the real packages are still there


def test_a_folder_with_only_sql_is_declared_without_python(extra_sources):
    _make_source(
        extra_sources,
        "zz_sql_only",
        sql="CREATE TABLE IF NOT EXISTS zz_mart.facts (id INT);",
    )

    assert discover().declared["zz_mart.facts"] == {"id": "int"}


def _notebook(path, *cells):
    path.parent.mkdir(parents=True, exist_ok=True)
    code = [{"cell_type": "code", "id": str(i), "source": [c]} for i, c in enumerate(cells)]
    path.write_text(json.dumps({"cells": code}))


def test_a_notebook_only_source_declares_its_tables_and_skips_landing_notebooks(extra_sources):
    package = extra_sources / "zz_notebooks"
    package.mkdir()
    (package / "__init__.py").write_text("")
    _notebook(package / "notebooks" / "ingest.ipynb", "print('writes files only')")
    _notebook(
        package / "notebooks" / "bronze.ipynb",
        'target = f"{catalog}.bronze.zz_prices"\n',
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {target} (week DATE, price DOUBLE)")',
    )

    assert discover().declared["bronze.zz_prices"] == {"week": "date", "price": "double"}


def test_a_notebook_that_creates_a_table_without_a_target_line_fails(extra_sources):
    package = extra_sources / "zz_no_target"
    package.mkdir()
    (package / "__init__.py").write_text("")
    _notebook(
        package / "notebooks" / "bronze.ipynb", 'spark.sql("CREATE TABLE IF NOT EXISTS t (a INT)")'
    )

    with pytest.raises(ValueError, match=r"bronze\.ipynb names no"):
        discover()


def test_a_duplicate_task_name_names_both_packages(extra_sources):
    _make_source(extra_sources, "zz_first", tasks=["same_task"])
    _make_source(extra_sources, "zz_second", tasks=["same_task"])

    with pytest.raises(ValueError, match=r"same_task.*sources\.zz_first.*sources\.zz_second"):
        discover()


def test_a_duplicate_table_names_both_packages(extra_sources):
    for name in ("zz_first", "zz_second"):
        _make_source(extra_sources, name, sql="CREATE TABLE IF NOT EXISTS silver.twice (id INT);")

    with pytest.raises(ValueError, match=r"silver\.twice.*sources\.zz_first.*sources\.zz_second"):
        discover()


def test_every_pipeline_task_comes_from_a_package():
    assert {
        "ingest_m5",
        "silver_sales_daily",
        "silver_weather_daily",
        "simulate_inventory",
        "dq_checks",
    } <= set(TASKS)
    assert "conformed.dim_store" in DECLARED


def _make_job(root, name, sql):
    """A job folder with one SQL step; like the real ones, it has no `__init__.py`."""
    (root / name).mkdir()
    (root / name / "01_tables.sql").write_text(sql)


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
    assert found.declared_by["silver.sales_daily"] == "sources.m5"
    assert "silver.hidden" not in found.declared


def test_a_table_declared_by_a_job_and_a_package_fails(extra_jobs, extra_sources):
    _make_source(extra_sources, "zz_src", sql="CREATE TABLE IF NOT EXISTS silver.twice (id INT);")
    _make_job(extra_jobs, "zz_job", "CREATE TABLE IF NOT EXISTS silver.twice (id INT);")

    with pytest.raises(ValueError, match=r"silver\.twice.*sources\.zz_src.*jobs\.zz_job"):
        discover()

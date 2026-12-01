import json

import pytest

from lakehouse.quality import declared_from_job_folder, declared_from_steps


def _notebook(folder, name, *cells, databricks=False):
    """A notebook with one code cell per text; `databricks` writes the UI export shape."""
    code = []
    for i, text in enumerate(cells):
        cell = {"cell_type": "code", "id": str(i), "source": text if databricks else [text]}
        if databricks:
            cell["metadata"] = {"application/vnd.databricks.v1+cell": {"title": "step"}}
        code.append(cell)
    (folder / name).write_text(json.dumps({"cells": code}))


def test_any_variable_name_declares_its_table(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'silver = f"{catalog}.silver.t"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {silver} (a INT)")',
    )

    assert declared_from_job_folder("jobs.x", str(tmp_path)) == {"silver.t": {"a": "int"}}


def test_an_inline_catalog_table_name_declares_its_table(tmp_path):
    _notebook(
        tmp_path,
        "02_gold.ipynb",
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {catalog}.gold.m (month DATE, avg_price DOUBLE)")',
    )

    assert declared_from_job_folder("jobs.x", str(tmp_path)) == {
        "gold.m": {"month": "date", "avg_price": "double"}
    }


def test_create_through_unresolved_variable_fails(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'other = f"{catalog}.silver.o"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {gold} (a INT)")',
    )

    with pytest.raises(ValueError, match=r"01_load\.ipynb: gold is not set as"):
        declared_from_job_folder("jobs.x", str(tmp_path))


def test_databricks_ipynb_metadata_is_read(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'target = f"{catalog}.bronze.b"\n'
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {target} (d DATE)")',
        databricks=True,
    )

    assert declared_from_job_folder("jobs.x", str(tmp_path)) == {"bronze.b": {"d": "date"}}


def test_a_struct_column_is_one_column(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'target = f"{catalog}.bronze.b"\n'
        'spark.sql(f"""CREATE TABLE IF NOT EXISTS {target} (\n'
        "  id INT,\n"
        "  daily STRUCT<\n    time: ARRAY<STRING>,\n    temp: ARRAY<DOUBLE>\n  > COMMENT 'a, b',\n"
        '  loc STRING\n)""")',
    )

    assert declared_from_job_folder("jobs.x", str(tmp_path))["bronze.b"] == {
        "id": "int",
        "daily": "struct<time:array<string>,temp:array<double>>",
        "loc": "string",
    }


def test_declared_from_steps_reads_file_texts_and_skips_other_files():
    sql = "USE IDENTIFIER(:catalog || '.gold');\nCREATE TABLE IF NOT EXISTS m (a INT);"

    assert declared_from_steps("jobs.x", {"01_m.sql": sql, "settings.yml": "description: x"}) == {
        "gold.m": {"a": "int"}
    }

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


def test_a_table_variable_declares_its_table_under_its_id(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'items = f"{silver}.items"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {items} (a INT)")',
    )

    assert declared_from_job_folder(tmp_path) == {"silver.items": {"a": "int"}}


def test_an_inline_parameter_table_name_declares_its_table(tmp_path):
    _notebook(
        tmp_path,
        "02_gold.ipynb",
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {gold}.m (month DATE, avg_price DOUBLE)")',
    )

    assert declared_from_job_folder(tmp_path) == {
        f"gold.{tmp_path.name}.m": {"month": "date", "avg_price": "double"}
    }


def test_bronze_and_gold_ids_carry_the_job_name(tmp_path):
    job = tmp_path / "fuel"
    job.mkdir()
    _notebook(
        job,
        "01_load.ipynb",
        'target = f"{bronze}.raw"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {target} (d DATE)")',
        databricks=True,
    )

    assert declared_from_job_folder(job) == {"bronze.fuel.raw": {"d": "date"}}


def test_create_through_unresolved_variable_fails(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'other = f"{silver}.o"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {gold_t} (a INT)")',
    )

    with pytest.raises(ValueError, match=r"01_load\.ipynb: gold_t is not set as"):
        declared_from_job_folder(tmp_path)


def test_a_create_of_a_bare_layer_table_fails(tmp_path):
    _notebook(tmp_path, "01_load.ipynb", 'spark.sql("CREATE TABLE IF NOT EXISTS silver.x (a INT)")')

    with pytest.raises(ValueError, match=r"01_load\.ipynb.*silver\.x"):
        declared_from_job_folder(tmp_path)


def test_a_struct_column_is_one_column(tmp_path):
    _notebook(
        tmp_path,
        "01_load.ipynb",
        'target = f"{silver}.b"\n'
        'spark.sql(f"""CREATE TABLE IF NOT EXISTS {target} (\n'
        "  id INT,\n"
        "  daily STRUCT<\n    time: ARRAY<STRING>,\n    temp: ARRAY<DOUBLE>\n  > COMMENT 'a, b',\n"
        '  loc STRING\n)""")',
    )

    assert declared_from_job_folder(tmp_path)["silver.b"] == {
        "id": "int",
        "daily": "struct<time:array<string>,temp:array<double>>",
        "loc": "string",
    }


def test_sql_steps_name_tables_through_identifier_or_a_use_line():
    identifier = "CREATE TABLE IF NOT EXISTS IDENTIFIER(:conformed || '.dim') (a INT);"
    use = "USE IDENTIFIER(:gold);\nCREATE TABLE IF NOT EXISTS m (b STRING);"

    assert declared_from_steps(
        "risk", {"01_d.sql": identifier, "02_m.sql": use, "settings.yml": "description: x"}
    ) == {"conformed.dim": {"a": "int"}, "gold.risk.m": {"b": "string"}}


def test_a_sql_create_without_a_parameter_fails():
    for sql in (
        "CREATE TABLE IF NOT EXISTS silver.x (a INT);",
        "CREATE TABLE IF NOT EXISTS x (a INT);",
        "CREATE TABLE IF NOT EXISTS IDENTIFIER(:landing || '.x') (a INT);",
    ):
        with pytest.raises(ValueError, match=r"jobs/j/01_a\.sql"):
            declared_from_steps("j", {"01_a.sql": sql})

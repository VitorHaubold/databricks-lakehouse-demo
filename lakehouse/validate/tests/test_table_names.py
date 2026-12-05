"""The gaps that let a step reach the wrong catalog: a catalog built from pieces, bare names in
notebooks, lowercase SQL and a `USE` of a parameter that holds no namespace."""

import json

from lakehouse.validate import validate

SETTINGS = "description: A test job\nkind: source\n"


def notebook(*cells):
    return json.dumps({"cells": [{"cell_type": "code", "source": [cell]} for cell in cells]})


def job(**steps):
    return {"jobs/x/settings.yml": SETTINGS, **{f"jobs/x/{f}": t for f, t in steps.items()}}


def ids(files):
    return [violation.rule_id for violation in validate(files)]


def test_rejects_a_catalog_built_from_pieces():
    nb = notebook('env = dbutils.widgets.get("env")\nx = spark.table(f"{env}_bronze.other.raw")')
    assert ids(job(**{"01_a.ipynb": nb})) == ["catalog.hard_coded"]
    sql = "SELECT * FROM IDENTIFIER(:env || '_bronze.other.raw');"
    assert ids(job(**{"01_a.sql": sql})) == ["catalog.hard_coded"]
    scope = notebook('domain = dbutils.widgets.get("domain")\nscope = f"{domain}_{env}"')
    assert ids(job(**{"01_a.ipynb": scope})) == []


def test_rejects_a_bare_table_name_in_a_notebook():
    for code in (
        'df.write.saveAsTable("items")',
        'x = spark.table("items")',
        'x = spark.table(f"silver.items")',
        'x = spark.table(f"items")',
        'df.write.saveAsTable(f"silver.items")',
        'df.write.insertInto("items")',
        'spark.sql("INSERT INTO items SELECT 1")',
    ):
        assert ids(job(**{"01_a.ipynb": notebook(code)})) == ["table.param"], code
    assert ids(job(**{"01_a.ipynb": notebook("%sql\nINSERT INTO items SELECT 1")})) == [
        "table.param"
    ]
    views = notebook(
        'df.createOrReplaceTempView("batch")\nx = spark.table("batch")',
        'spark.sql("CREATE TEMP VIEW v AS SELECT 1")\ny = spark.sql("SELECT * FROM v")',
        'silver = dbutils.widgets.get("silver")\nz = spark.sql(f"SELECT * FROM {silver}.items")',
    )
    assert ids(job(**{"01_a.ipynb": views})) == []


def test_scans_lowercase_sql_in_a_notebook():
    nb = notebook('spark.sql("insert into silver.items select 1")')
    [violation] = validate(job(**{"01_a.ipynb": nb}))
    assert violation.rule_id == "table.param" and "silver.items" in violation.message


def test_use_must_name_a_namespace_of_the_kind():
    sql = "USE IDENTIFIER(:domain);\nINSERT INTO items SELECT 1;"
    assert ids(job(**{"01_a.sql": sql})) == ["table.param", "table.param"]
    gold_in_source = "USE IDENTIFIER(:gold);\nINSERT INTO items SELECT 1;"
    assert "table.param" in ids(job(**{"01_a.sql": gold_in_source}))
    assert ids(job(**{"01_a.sql": "USE IDENTIFIER(:silver);\nINSERT INTO items SELECT 1;"})) == []

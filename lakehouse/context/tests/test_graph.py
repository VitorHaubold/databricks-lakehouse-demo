import json

from lakehouse.config import resolve
from lakehouse.context import build_graph, merge

SETTINGS = "description: A test job\nkind: mart\n"
SQL_TABLE = (
    "USE IDENTIFIER(:{schema});\n"
    "CREATE TABLE IF NOT EXISTS {table} (a INT COMMENT 'x') USING DELTA;\n"
)
READ_ITEMS = "SELECT * FROM IDENTIFIER(:silver || '.items');"


def notebook(code):
    return json.dumps({"cells": [{"cell_type": "code", "source": [code]}]})


def job(name, settings=SETTINGS, **steps):
    """The files of one job folder, keyed by repo path; `steps` maps file name to text."""
    files = {f"jobs/{name}/{file}": text for file, text in steps.items()}
    files[f"jobs/{name}/settings.yml"] = settings
    return files


def edges(graph, kind):
    return {(e.src, e.dst) for e in graph.edges if e.kind == kind}


def node_ids(graph, kind):
    return {n.id for n in graph.nodes if n.kind == kind}


def test_job_owns_the_tables_its_steps_create():
    sql = SQL_TABLE.format(schema="gold", table="fact_x")
    code = 'items = f"{silver}.items"\nspark.sql(f"CREATE TABLE IF NOT EXISTS {items} (a INT)")'
    graph = build_graph(job("a", **{"01_x.sql": sql, "02_y.ipynb": notebook(code)}))

    assert node_ids(graph, "job") == {"job:a"}
    assert node_ids(graph, "step") == {"step:a/01_x", "step:a/02_y"}
    assert edges(graph, "HAS_STEP") == {("job:a", "step:a/01_x"), ("job:a", "step:a/02_y")}
    assert edges(graph, "OWNS") == {
        ("job:a", "table:gold.a.fact_x"),
        ("job:a", "table:silver.items"),
    }
    assert edges(graph, "WRITES") == {
        ("step:a/01_x", "table:gold.a.fact_x"),
        ("step:a/02_y", "table:silver.items"),
    }
    table = next(n for n in graph.nodes if n.id == "table:gold.a.fact_x")
    assert (table.name, table.attrs["owner"]) == ("gold.a.fact_x", "a")
    assert json.loads(table.attrs["columns"]) == {"a": "int"}


def test_run_after_becomes_an_edge_to_the_table():
    files = {
        **job("a", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="items")}),
        **job("b", SETTINGS + "run_after:\n  - silver.items\n  - ops.dq_results\n  - gold.x\n"),
    }
    graph = build_graph(files)

    assert edges(graph, "RUNS_AFTER") == {
        ("job:b", "table:silver.items"),
        ("job:b", "table:ops.dq_results"),
    }
    assert "table:ops.dq_results" in node_ids(graph, "table")  # no edge points at a missing node
    # gold.x is not a run_after id: the validator reports it, the graph leaves it out.


def test_sql_step_reads_are_parsed():
    sql = (
        "USE IDENTIFIER(:gold);\n"
        "CREATE TABLE IF NOT EXISTS fact_x (a INT) USING DELTA;\n"
        "-- FROM IDENTIFIER(:silver || '.in_a_comment')\n"
        "INSERT INTO fact_x\n"
        "WITH recent AS (SELECT * FROM IDENTIFIER(:silver || '.sales_daily'))\n"
        "SELECT r.a, EXTRACT(DAY FROM r.d) FROM recent r\n"
        "JOIN IDENTIFIER(:conformed || '.dim_store') AS s ON s.a = r.a\n"
        "WHERE r.a IN (SELECT a FROM fact_x);\n"
    )
    graph = build_graph(job("a", **{"01_x.sql": sql}))

    assert edges(graph, "READS") == {
        ("step:a/01_x", "table:silver.sales_daily"),
        ("step:a/01_x", "table:conformed.dim_store"),
    }  # not the CTE, the comment, the step's own table or a column


def test_unqualified_read_of_a_table_in_the_same_schema_is_found():
    files = job(
        "a",
        **{
            "01_x.sql": SQL_TABLE.format(schema="gold", table="fact_x"),
            "02_y.sql": SQL_TABLE.format(schema="gold", table="fact_y") + "SELECT * FROM fact_x;",
        },
    )

    assert edges(build_graph(files), "READS") == {("step:a/02_y", "table:gold.a.fact_x")}


def test_notebook_reads_are_parsed():
    code = (
        'sales = f"{silver}.sales_daily"\n'
        'a = spark.table(f"{bronze}.m5_calendar")\n'
        "b = spark.read.table(sales)\n"
        'c = spark.sql(f"SELECT * FROM {ops}.dq_results r JOIN {sales} s ON 1 = 1")\n'
        'd = spark.readStream.table(f"{bronze}.m5_sales_wide")\n'
        'e = session.table(f"{silver}.items")\n'
        'f = spark.table(f"{catalog}.silver.old")\n'
    )
    graph = build_graph(job("a", **{"01_x.ipynb": notebook(code)}))

    assert edges(graph, "READS") == {
        ("step:a/01_x", "table:bronze.a.m5_calendar"),
        ("step:a/01_x", "table:silver.sales_daily"),
        ("step:a/01_x", "table:ops.dq_results"),
        ("step:a/01_x", "table:bronze.a.m5_sales_wide"),
        ("step:a/01_x", "table:silver.items"),
    }  # not the v2 {catalog} name, which the validator reports


def test_a_source_job_owns_its_landing_volume():
    graph = build_graph(job("feed", "description: Landing only\nkind: source\n"))

    assert node_ids(graph, "job") == {"job:feed"}
    assert node_ids(graph, "volume") == {"volume:landing.feed"}
    assert {e.kind for e in graph.edges if e.src == "job:feed"} <= {"OWNS"}
    assert edges(graph, "RUNS_AFTER") | edges(graph, "READS") | edges(graph, "WRITES") == set()


def test_job_with_nothing_declared_has_no_edges_of_its_own():
    graph = build_graph(job("empty"))

    assert node_ids(graph, "job") == {"job:empty"}
    assert [e for e in graph.edges if e.src == "job:empty" or e.dst == "job:empty"] == []


def test_a_job_that_cannot_be_read_still_gives_a_graph():
    files = job("a", "{not: [valid", **{"01_x.sql": "CREATE TABLE no_schema (a INT);"})

    assert node_ids(build_graph(files), "job") == {"job:a"}


def test_every_rule_is_a_node_applied_to_what_it_checks():
    graph = build_graph(job("a", **{"01_x.ipynb": notebook("x = 1"), "02_y.sql": "SELECT 1"}))

    assert "rule:notebook.linear" in node_ids(graph, "rule")
    applies = edges(graph, "APPLIES_TO")
    assert ("rule:notebook.linear", "step:a/01_x") in applies
    assert ("rule:notebook.linear", "step:a/02_y") not in applies
    assert not [e for e in graph.edges if e.dst == "job:a"]


def test_merge_replaces_one_job_and_keeps_the_others():
    old = {
        **job("a", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="old_a")}),
        **job("b", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="b_table")}),
    }
    new = job("a", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="new_a")})

    graph = merge(build_graph(old), build_graph(new))

    assert node_ids(graph, "job") == {"job:a", "job:b"}
    assert node_ids(graph, "table") == {"table:silver.new_a", "table:silver.b_table"}
    assert edges(graph, "OWNS") == {
        ("job:a", "table:silver.new_a"),
        ("job:b", "table:silver.b_table"),
    }
    assert graph == merge(graph, build_graph(new))  # merging again changes nothing


def test_merge_keeps_a_read_of_a_table_the_replaced_job_no_longer_owns():
    old = {
        **job("a", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="items")}),
        **job("b", **{"01_y.sql": READ_ITEMS}),
    }
    graph = merge(build_graph(old), build_graph(job("a")))

    assert edges(graph, "READS") == {("step:b/01_y", "table:silver.items")}
    assert "table:silver.items" in node_ids(graph, "table")  # the edge still has its end


def test_merge_keeps_the_facts_of_a_table_the_overlay_only_reads():
    base = build_graph(job("a", **{"01_x.sql": SQL_TABLE.format(schema="silver", table="items")}))
    overlay = build_graph(
        job("b", **{"01_y.sql": SQL_TABLE.format(schema="gold", table="t") + READ_ITEMS})
    )

    graph = merge(base, overlay)

    table = next(n for n in graph.nodes if n.id == "table:silver.items")
    assert table.attrs["owner"] == "a"
    assert ("step:b/01_y", "table:silver.items") in edges(graph, "READS")


def test_every_table_node_is_a_table_id_that_resolves():
    files = {
        **job("a", **{"01_x.sql": SQL_TABLE.format(schema="gold", table="fact_x")}),
        **job("b", SETTINGS + "run_after: [conformed.dim]\n", **{"01_y.sql": READ_ITEMS}),
    }
    for node in build_graph(files).nodes:
        if node.kind == "table":
            assert resolve("dev", "acme", node.name).startswith("dev_")

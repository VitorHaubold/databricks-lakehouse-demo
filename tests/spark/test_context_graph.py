"""The context_graph task: the job graph is written to the three ops.context tables."""

import json
from importlib.metadata import version

import pytest

from lakehouse.context.task import context_graph
from lakehouse.quality import ops_declared
from lakehouse.runtime import TaskContext
from lakehouse.tasks import build_tasks
from lakehouse.validate import RULES

pytestmark = pytest.mark.spark

FILES = {
    "jobs/a/settings.yml": "description: Job a\nkind: source\n",
    "jobs/a/01_x.sql": (
        "USE IDENTIFIER(:silver);\nCREATE TABLE IF NOT EXISTS items (item_id STRING) USING DELTA;\n"
    ),
    "jobs/b/settings.yml": "description: Job b\nkind: mart\nrun_after:\n  - silver.items\n",
    "jobs/b/01_y.sql": "SELECT * FROM IDENTIFIER(:silver || '.items');",
}


@pytest.fixture
def run(spark, names):
    def call(files=FILES, version="2.0.0"):
        return context_graph(TaskContext(spark, names, "dev", "acme", "r1"), files, version)

    return call


def _rows(spark, names, table):
    return [r.asDict() for r in spark.table(names.table(table)).collect()]


def _counts(spark, names):
    return [spark.table(names.table(t)).count() for t in ("context_nodes", "context_edges")]


def test_the_three_tables_hold_the_graph_and_the_rules(spark, names, run):
    written = run()

    nodes = {r["id"]: r for r in _rows(spark, names, "context_nodes")}
    assert {"job:a", "job:b", "table:silver.items", "step:b/01_y"} <= set(nodes)
    assert nodes["table:silver.items"]["attrs"]["owner"] == "a"
    assert json.loads(nodes["table:silver.items"]["attrs"]["columns"]) == {"item_id": "string"}
    edges = {(r["src"], r["dst"], r["kind"]) for r in _rows(spark, names, "context_edges")}
    assert ("step:b/01_y", "table:silver.items", "READS") in edges
    assert ("job:b", "table:silver.items", "RUNS_AFTER") in edges
    rules = {r["id"]: r for r in _rows(spark, names, "context_rules")}
    assert {rule.id for rule in RULES} <= set(rules)
    assert rules["notebook.linear"]["fix"]
    assert written == len(nodes) + len(edges) + len(rules)


def test_context_tables_have_the_declared_columns(spark, names, run):
    run()

    # context_calls is written by the App, but the task creates it so the App finds it.
    for table in ("context_nodes", "context_edges", "context_rules", "context_calls"):
        actual = {f.name for f in spark.table(names.table(table)).schema.fields}
        assert actual == set(ops_declared()[f"ops.{table}"])


def test_the_minimum_version_is_the_version_passed(spark, names, run):
    run(version="2.3.1")

    rows = [r for r in _rows(spark, names, "context_rules") if r["id"] == "min_version"]
    assert [r["text"] for r in rows] == ["2.3.1"]


def test_running_twice_overwrites_instead_of_appending(spark, names, run):
    run()
    first = _counts(spark, names)
    run()

    assert _counts(spark, names) == first


def test_a_changed_job_replaces_the_old_graph(spark, names, run):
    run()
    run({"jobs/a/settings.yml": "description: Only a\nkind: source\n"})

    ids = {r["id"] for r in _rows(spark, names, "context_nodes")}
    assert "job:b" not in ids and "job:a" in ids


def test_the_run_is_recorded_and_succeeds_without_lineage_access(spark, names, run):
    # Local Spark has no system.access.table_lineage; the task still succeeds.
    run()

    runs = spark.table(names.table("pipeline_runs")).where("task_name = 'context_graph'")
    assert [r["status"] for r in runs.collect()][-1] == "success"


def test_the_registered_task_writes_the_graph_of_the_jobs_folder(spark, names, jobs_dir):
    build_tasks(jobs_dir)["context_graph"](TaskContext(spark, names, "dev", "acme", "r1"))

    nodes = {r["id"] for r in _rows(spark, names, "context_nodes")}
    assert {"job:items", "job:risk", "table:silver.dim_item", "table:gold.risk.fact_items"} <= nodes
    rows = [r for r in _rows(spark, names, "context_rules") if r["id"] == "min_version"]
    assert [r["text"] for r in rows] == [version("lakehouse-platform")]

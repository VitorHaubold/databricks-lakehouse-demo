"""dq_checks fails a run whose tables differ from the declared columns or break the contract.

The job folders are the hand-made ones in tests/fixtures/jobs.
"""

import pytest

from lakehouse.quality import ensure_ops_tables
from lakehouse.tasks import main

pytestmark = pytest.mark.spark

VIEW = "gold.vw_items"
DIM_ITEM = "item_id STRING, dept_id STRING, category_id STRING"


@pytest.fixture
def declared_tables(spark, names):
    """Every table the fixture jobs declare, built from their SQL steps, plus the view."""
    for key in ("conformed.dim_item", "gold.fact_items"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table(*key.split('.'))}")
    spark.sql(f"DROP VIEW IF EXISTS {names.table(*VIEW.split('.'))}")
    ensure_ops_tables(spark, names)
    spark.sql(f"CREATE TABLE {names.table('conformed', 'dim_item')} ({DIM_ITEM}) USING DELTA")
    spark.sql(f"CREATE TABLE {names.table('gold', 'fact_items')} (item_id STRING, units INT)")
    _create_view(spark, names, "d.item_id, d.dept_id, f.units")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {names.table('silver', 'scratch')} (a INT) USING DELTA")


def _create_view(spark, names, columns):
    spark.sql(
        f"CREATE OR REPLACE VIEW {names.table(*VIEW.split('.'))} AS SELECT {columns} "
        f"FROM {names.table('conformed', 'dim_item')} d "
        f"JOIN {names.table('gold', 'fact_items')} f ON f.item_id = d.item_id"
    )


def _dq_checks(jobs_dir):
    return main(["--task", "dq_checks", "--env", "dev", "--catalog", "spark_catalog",
                 "--run-id", "r1", "--jobs-dir", str(jobs_dir)])  # fmt: skip


def _recreate_dim_item(spark, names, columns):
    table = names.table("conformed", "dim_item")
    spark.sql(f"DROP TABLE {table}")
    spark.sql(f"CREATE TABLE {table} ({columns}) USING DELTA")


def test_dq_checks_passes_when_the_tables_match_what_the_jobs_declare(declared_tables, jobs_dir):
    assert _dq_checks(jobs_dir) == 0  # an undeclared table (silver.scratch) is ignored


def test_dq_checks_fails_on_an_added_a_removed_and_a_retyped_column(
    spark, names, declared_tables, jobs_dir
):
    cases = [
        (DIM_ITEM + ", extra INT", "conformed.dim_item: unexpected column extra"),
        ("item_id STRING, dept_id STRING", "conformed.dim_item: column category_id missing"),
        (
            "item_id STRING, dept_id INT, category_id STRING",
            "conformed.dim_item: dept_id is int, declared string",
        ),
    ]
    for columns, message in cases:
        _recreate_dim_item(spark, names, columns)

        with pytest.raises(RuntimeError, match="Data quality checks failed") as failure:
            _dq_checks(jobs_dir)

        assert f"schema drift {message}" in str(failure.value)


def test_dq_checks_fails_when_a_view_loses_a_contract_column(
    spark, names, declared_tables, jobs_dir
):
    _create_view(spark, names, "d.item_id, d.dept_id")

    with pytest.raises(RuntimeError) as failure:
        _dq_checks(jobs_dir)

    assert f"contract {VIEW}: column units missing" in str(failure.value)

"""dq_checks fails a run whose tables differ from the declared columns or break the contract.

The job folders are the hand-made ones in tests/fixtures/jobs.
"""

import pytest

from lakehouse.quality import ensure_ops_tables
from lakehouse.runtime import TaskContext
from lakehouse.tasks import discover, dq_checks, platform_declared

pytestmark = pytest.mark.spark

VIEW = "gold.vw_items"
DIM_ITEM = "item_id STRING, dept_id STRING, category_id STRING"


@pytest.fixture
def declared_tables(spark, names, resolve):
    """Every table the fixture jobs declare, built from their SQL steps, plus the view."""
    for key in ("conformed.dim_item", "gold.fact_items"):
        spark.sql(f"DROP TABLE IF EXISTS {resolve(key)}")
    spark.sql(f"DROP VIEW IF EXISTS {resolve(VIEW)}")
    ensure_ops_tables(spark, names)
    spark.sql(f"CREATE TABLE {resolve('conformed.dim_item')} ({DIM_ITEM}) USING DELTA")
    spark.sql(f"CREATE TABLE {resolve('gold.fact_items')} (item_id STRING, units INT)")
    _create_view(spark, resolve, "d.item_id, d.dept_id, f.units")
    spark.sql(f"CREATE TABLE IF NOT EXISTS {resolve('silver.scratch')} (a INT) USING DELTA")


def _create_view(spark, resolve, columns):
    spark.sql(
        f"CREATE OR REPLACE VIEW {resolve(VIEW)} AS SELECT {columns} "
        f"FROM {resolve('conformed.dim_item')} d "
        f"JOIN {resolve('gold.fact_items')} f ON f.item_id = d.item_id"
    )


def _dq_checks(spark, names, resolve, jobs_dir):
    found = discover(jobs_dir, base=platform_declared())
    ctx = TaskContext(spark, names, "dev", "acme", "r1")
    return dq_checks(ctx, found.declared, found.contract, resolve)


def _recreate_dim_item(spark, resolve, columns):
    table = resolve("conformed.dim_item")
    spark.sql(f"DROP TABLE {table}")
    spark.sql(f"CREATE TABLE {table} ({columns}) USING DELTA")


def test_dq_checks_passes_when_the_tables_match_what_the_jobs_declare(
    spark, names, resolve, declared_tables, jobs_dir
):
    # An undeclared table (silver.scratch) is ignored.
    assert _dq_checks(spark, names, resolve, jobs_dir) == 0


def test_dq_checks_fails_on_an_added_a_removed_and_a_retyped_column(
    spark, names, resolve, declared_tables, jobs_dir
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
        _recreate_dim_item(spark, resolve, columns)

        with pytest.raises(RuntimeError, match="Data quality checks failed") as failure:
            _dq_checks(spark, names, resolve, jobs_dir)

        assert f"schema drift {message}" in str(failure.value)


def test_dq_checks_fails_when_a_view_loses_a_contract_column(
    spark, names, resolve, declared_tables, jobs_dir
):
    _create_view(spark, resolve, "d.item_id, d.dept_id")

    with pytest.raises(RuntimeError) as failure:
        _dq_checks(spark, names, resolve, jobs_dir)

    assert f"contract {VIEW}: column units missing" in str(failure.value)

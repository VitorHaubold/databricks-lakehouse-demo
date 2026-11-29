"""The dq_checks task: a failed rule, stale gold or a wrong row count fails the run.

Called without declarations, so only these checks run; test_schema_drift.py covers the rest.
"""

from datetime import date

import pytest
from pipeline_parts import ensure_all_silver_tables

from datamarts.stockout_risk import dq_checks
from lakehouse.quality import ensure_ops_tables
from lakehouse.runtime import TaskContext

pytestmark = pytest.mark.spark

SALES_DAY = date(2016, 4, 24)


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    for layer, table in (
        ("silver", "sales_daily"),
        ("stockout_risk", "fact_stockout_risk"),
        ("ops", "dq_results"),
        ("ops", "pipeline_runs"),
    ):
        spark.sql(f"DROP TABLE IF EXISTS {names.table(layer, table)}")
    ensure_all_silver_tables(spark, names)
    ensure_ops_tables(spark, names)


def _load(spark, names, risk_rows, dq_rows=()):
    """Silver sales for two series on SALES_DAY, gold risk rows as (as-of key, item) pairs."""
    spark.createDataFrame(
        [("CA_1", "A", SALES_DAY, 1, "weekly_feed"), ("CA_1", "B", SALES_DAY, 2, "weekly_feed")],
        "store_id STRING, item_id STRING, sales_date DATE, units_sold INT, record_source STRING",
    ).createOrReplaceTempView("hand_made_sales")
    spark.sql(
        f"INSERT INTO {names.table('silver', 'sales_daily')} "
        "(store_id, item_id, sales_date, units_sold, record_source) SELECT * FROM hand_made_sales"
    )
    spark.createDataFrame(
        [(key, "CA_1", item) for key, item in risk_rows],
        "as_of_date_key INT, store_id STRING, item_id STRING",
    ).write.saveAsTable(names.table("stockout_risk", "fact_stockout_risk"))
    spark.createDataFrame(
        dq_rows,
        "run_id STRING, table_name STRING, rule_name STRING, rows_checked BIGINT, "
        "rows_failed BIGINT, passed BOOLEAN",
    ).createOrReplaceTempView("hand_made_dq")
    spark.sql(
        f"INSERT INTO {names.table('ops', 'dq_results')} "
        "(run_id, table_name, rule_name, rows_checked, rows_failed, passed) "
        "SELECT * FROM hand_made_dq"
    )


def _run(spark, names):
    return dq_checks(TaskContext(spark, names, "dev", "r1", None))


def test_dq_checks_passes_when_gold_matches_silver(spark, names):
    _load(
        spark,
        names,
        [(20160424, "A"), (20160424, "B"), (20160417, "A")],  # an older snapshot is ignored
        [
            ("r1", "sales_daily", "keys_not_null", 2, 0, True),
            ("other", "sales_daily", "units_sold_non_negative", 2, 1, False),
        ],
    )

    assert _run(spark, names) == 1  # one rule result of this run

    runs = spark.table(names.table("ops", "pipeline_runs")).where("task_name = 'dq_checks'")
    assert [(r["status"], r["rows_out"]) for r in runs.collect()] == [("success", 1)]


def test_dq_checks_fails_on_stale_gold(spark, names):
    _load(spark, names, [(20160417, "A"), (20160417, "B")])

    with pytest.raises(RuntimeError, match="stale gold"):
        _run(spark, names)


def test_dq_checks_fails_on_a_wrong_row_count_and_a_failed_rule(spark, names):
    _load(
        spark,
        names,
        [(20160424, "A")],
        [("r1", "sales_daily", "units_sold_non_negative", 2, 1, False)],
    )

    with pytest.raises(RuntimeError, match=r"rule failed.*row count"):
        _run(spark, names)

"""The dq_checks task: a failed rule of this run fails the run.

Called without declarations, so only the rules are checked; test_schema_drift.py covers drift and
the consumer contract.
"""

import pytest

from lakehouse.quality import ensure_ops_tables
from lakehouse.runtime import TaskContext
from lakehouse.tasks import dq_checks

pytestmark = pytest.mark.spark


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    for table in ("dq_results", "pipeline_runs"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    ensure_ops_tables(spark, names)


def _record(spark, names, dq_rows):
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
    return dq_checks(TaskContext(spark, names, "dev", "r1"), declared={}, contract={})


def test_dq_checks_passes_when_the_rules_of_this_run_passed(spark, names):
    _record(
        spark,
        names,
        [
            ("r1", "sales_daily", "keys_not_null", 2, 0, True),
            ("other", "sales_daily", "units_sold_non_negative", 2, 1, False),  # another run
        ],
    )

    assert _run(spark, names) == 1  # one rule result of this run

    runs = spark.table(names.table("ops", "pipeline_runs")).where("task_name = 'dq_checks'")
    assert [(r["status"], r["rows_out"]) for r in runs.collect()] == [("success", 1)]


def test_dq_checks_fails_on_a_failed_rule_of_this_run_and_records_the_failure(spark, names):
    _record(
        spark,
        names,
        [
            ("r1", "sales_daily", "keys_not_null", 2, 0, True),
            ("r1", "sales_daily", "units_sold_non_negative", 2, 1, False),
        ],
    )

    with pytest.raises(RuntimeError, match=r"rule failed: sales_daily\.units_sold_non_negative"):
        _run(spark, names)

    runs = spark.table(names.table("ops", "pipeline_runs")).where("task_name = 'dq_checks'")
    assert [r["status"] for r in runs.collect()] == ["failed"]

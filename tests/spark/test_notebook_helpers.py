from datetime import UTC, datetime

import pytest

from lakehouse.quality import check
from lakehouse.runtime import log_run

pytestmark = pytest.mark.spark

RULES = {"temperature_in_range": "temp_max_c BETWEEN -40 AND 55"}


def test_check_quarantines_failing_rows(spark, names):
    rows = [("a", 20.0), ("b", 30.0), ("c", 99.0)]
    df = spark.createDataFrame(rows, "id STRING, temp_max_c DOUBLE")

    valid = check(spark, names.catalog, "silver.weather_daily", df, RULES, "run-check")

    assert sorted(row.id for row in valid.collect()) == ["a", "b"]
    quarantined = spark.table(names.table("ops", "quarantine")).where("run_id = 'run-check'")
    assert [r.rule_name for r in quarantined.collect()] == ["temperature_in_range"]
    results = spark.table(names.table("ops", "dq_results")).where("run_id = 'run-check'").collect()
    assert [(r.rule_name, r.rows_checked, r.rows_failed) for r in results] == [
        ("temperature_in_range", 3, 1)
    ]


def test_check_without_rules_fails(spark, names):
    df = spark.createDataFrame([("a", 1.0)], "id STRING, temp_max_c DOUBLE")
    with pytest.raises(ValueError):
        check(spark, names.catalog, "silver.weather_daily", df, {}, "run-none")


def test_log_run_writes_one_pipeline_runs_row(spark, names):
    started = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)

    log_run(spark, names.catalog, "run-log", "03_silver", 7, started)

    rows = spark.table(names.table("ops", "pipeline_runs")).where("run_id = 'run-log'").collect()
    assert len(rows) == 1
    row = rows[0]
    assert (row.task_name, row.env, row.rows_in, row.rows_out, row.status) == (
        "03_silver",
        names.catalog.split("_", 1)[0],
        7,
        7,
        "success",
    )

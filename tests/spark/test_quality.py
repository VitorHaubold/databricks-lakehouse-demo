from datetime import date

import pytest
from pipeline_parts import RULES

from lakehouse.quality import (
    ReconResult,
    ensure_ops_tables,
    record,
    record_reconciliation,
    split,
)
from sources.m5 import reconcile_backfill

pytestmark = pytest.mark.spark

SALES_COLUMNS = (
    "store_id STRING, item_id STRING, sales_date DATE, units_sold INT, "
    "_is_known_store BOOLEAN, _is_known_item BOOLEAN"
)
DAY = date(2016, 4, 1)


def _sales(spark, rows):
    return spark.createDataFrame(rows, SALES_COLUMNS)


def _good(item: str) -> tuple:
    return ("CA_1", item, DAY, 5, True, True)


def test_split_routes_each_bad_row_once(spark):
    df = _sales(
        spark,
        [
            _good("A"),
            _good("B"),
            _good("C"),
            (None, "D", DAY, 5, True, True),
            ("CA_1", "E", DAY, -1, True, True),
            ("XX_9", "F", DAY, 5, False, True),
        ],
    )
    valid, quarantined, results = split(df, "sales_daily", RULES["sales_daily"], "run-1")

    assert valid.columns == df.columns
    assert valid.count() == 3
    rules = {r["rule_name"] for r in quarantined.collect()}
    assert rules == {"keys_not_null", "units_sold_non_negative", "known_store_and_item"}
    assert quarantined.count() == 3
    row = quarantined.where("rule_name = 'units_sold_non_negative'").first()
    assert row["run_id"] == "run-1"
    assert row["source_table"] == "sales_daily"
    assert '"item_id":"E"' in row["record_json"]
    assert row["quarantined_ts"] is not None

    failed = {r.rule_name: r.rows_failed for r in results}
    assert failed == {
        "keys_not_null": 1,
        "units_sold_non_negative": 1,
        "known_store_and_item": 1,
    }
    assert all(r.rows_checked == 6 for r in results)
    assert not any(r.passed for r in results)


def test_null_counts_as_failure(spark):
    df = _sales(spark, [_good("A"), ("CA_1", "B", DAY, None, True, True)])
    valid, quarantined, results = split(df, "sales_daily", RULES["sales_daily"], "run-1")

    assert valid.count() == 1
    assert quarantined.first()["rule_name"] == "units_sold_non_negative"
    assert {r.rule_name: r.passed for r in results}["units_sold_non_negative"] is False


def test_first_failing_rule_names_the_row_but_every_rule_counts_it(spark):
    df = _sales(spark, [(None, "A", DAY, -1, True, True)])
    _, quarantined, results = split(df, "sales_daily", RULES["sales_daily"], "run-1")

    assert quarantined.count() == 1
    assert quarantined.first()["rule_name"] == "keys_not_null"
    failed = {r.rule_name: r.rows_failed for r in results}
    assert failed["keys_not_null"] == 1
    assert failed["units_sold_non_negative"] == 1


def test_a_table_without_rules_is_an_error(spark):
    with pytest.raises(ValueError):
        split(_sales(spark, []), "nope", (), "run-1")


def _wide(spark, rows):
    return spark.createDataFrame(
        rows, "id STRING, store_id STRING, d_1 STRING, d_2 STRING, d_3 STRING"
    )


def _silver(spark, rows):
    return spark.createDataFrame(rows, "store_id STRING, units_sold INT, record_source STRING")


def _by_name(results):
    return {r.check_name: r for r in results}


def test_reconcile_matches_and_detects_missing_cells(spark):
    wide = _wide(spark, [("a", "CA_1", "1", "2", "3"), ("b", "CA_1", "4", "5", "6")])
    rows = [("CA_1", n, "legacy_backfill") for n in (1, 2, 3, 4, 5, 6)]
    checks = _by_name(reconcile_backfill(wide, _silver(spark, rows), 0))
    assert checks["rows_x_day_columns"] == ReconResult("rows_x_day_columns", 6, 6)
    assert checks["total_units"] == ReconResult("total_units", 21, 21)
    assert all(c.matches for c in checks.values())

    checks = _by_name(reconcile_backfill(wide, _silver(spark, rows[:-1]), 0))
    assert not checks["rows_x_day_columns"].matches
    assert checks["rows_x_day_columns"].lakehouse_value == 5


def test_reconcile_counts_quarantined_cells(spark):
    wide = _wide(spark, [("a", "CA_1", "1", "oops", "3"), ("b", "CA_1", "4", "5", "-2")])
    rows = [("CA_1", n, "legacy_backfill") for n in (1, 3, 4, 5)]
    rows.append(("CA_1", 99, "weekly_feed"))
    checks = _by_name(reconcile_backfill(wide, _silver(spark, rows), 2))
    assert checks["rows_x_day_columns"].matches
    assert checks["total_units"] == ReconResult("total_units", 13, 13)


def test_record_appends_to_ops_tables(spark, names):
    for table in ("quarantine", "dq_results", "reconciliation"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    ensure_ops_tables(spark, names)
    ensure_ops_tables(spark, names)

    df = _sales(spark, [_good("A"), (None, "B", DAY, 1, True, True)])
    _, quarantined, results = split(df, "sales_daily", RULES["sales_daily"], "run-7")
    record(spark, names, quarantined, results, "run-7")
    record_reconciliation(spark, names, [ReconResult("total_units", 3, 4)], "run-7")

    assert spark.table(names.table("ops", "quarantine")).count() == 1
    dq = spark.table(names.table("ops", "dq_results")).where("rule_name = 'keys_not_null'")
    assert dq.first()["rows_failed"] == 1
    assert dq.first()["passed"] is False
    recon = spark.table(names.table("ops", "reconciliation")).first()
    assert (recon["check_name"], recon["matches"]) == ("total_units", False)
    comment = spark.sql(f"DESCRIBE TABLE EXTENDED {names.table('ops', 'dq_results')}")
    assert comment.where("col_name = 'Comment'").count() == 1

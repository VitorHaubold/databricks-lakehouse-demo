from datetime import date

import pytest

from stockout_radar.quality import ensure_ops_tables
from stockout_radar.silver import ensure_silver_tables
from stockout_radar.tasks import main

pytestmark = pytest.mark.spark


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    spark.sql(f"DROP TABLE IF EXISTS {names.table('silver', 'sales_daily')}")
    spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', 'm5_sales_wide')}")
    for table in ("quarantine", "dq_results", "reconciliation", "pipeline_runs"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    ensure_silver_tables(spark, names)
    ensure_ops_tables(spark, names)


def _load(spark, names, silver_rows):
    """Two wide rows with two day columns each (units 1+2+3+4), and the given silver rows."""
    spark.createDataFrame(
        [("CA_1", "A", "1", "2"), ("CA_1", "B", "3", "4")],
        "store_id STRING, item_id STRING, d_1 STRING, d_2 STRING",
    ).write.saveAsTable(names.table("bronze", "m5_sales_wide"))
    spark.createDataFrame(
        silver_rows, "store_id STRING, item_id STRING, sales_date DATE, units_sold INT"
    ).createOrReplaceTempView("hand_made_silver")
    spark.sql(
        f"INSERT INTO {names.table('silver', 'sales_daily')} "
        "(store_id, item_id, sales_date, units_sold, record_source) "
        "SELECT *, 'legacy_backfill' FROM hand_made_silver"
    )


def _run():
    return main(["--task", "reconcile", "--env", "dev", "--catalog", "spark_catalog"])


def _recorded(spark, names):
    return spark.table(names.table("ops", "reconciliation")).collect()


def test_reconcile_passes_when_silver_matches(spark, names):
    day = [date(2016, 4, 1), date(2016, 4, 2)]
    _load(spark, names, [("CA_1", "A", day[0], 1), ("CA_1", "A", day[1], 2),
                         ("CA_1", "B", day[0], 3), ("CA_1", "B", day[1], 4)])  # fmt: skip

    assert _run() == 0

    assert [(r["check_name"], r["matches"]) for r in _recorded(spark, names)] == [
        ("rows_x_day_columns", True),
        ("total_units", True),
    ]


def test_reconcile_records_then_raises_on_a_missing_row(spark, names):
    day = [date(2016, 4, 1), date(2016, 4, 2)]
    _load(
        spark, names, [("CA_1", "A", day[0], 1), ("CA_1", "A", day[1], 2), ("CA_1", "B", day[0], 3)]
    )

    with pytest.raises(RuntimeError, match="rows_x_day_columns"):
        _run()

    assert len(_recorded(spark, names)) == 2
    assert not all(r["matches"] for r in _recorded(spark, names))

from datetime import date

import pytest

from stockout_radar.quality import ensure_ops_tables
from stockout_radar.silver import ensure_silver_tables
from stockout_radar.tasks import main

pytestmark = pytest.mark.spark

SALES_COLUMNS = "store_id STRING, item_id STRING, sales_date DATE, units_sold INT"
SILVER = ("sales_daily", "sim_inventory_daily", "sim_purchase_orders")
FIRST = date(2016, 4, 1)


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    for table in SILVER:
        spark.sql(f"DROP TABLE IF EXISTS {names.table('silver', table)}")
    spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', 'm5_sales_wide')}")
    for table in ("quarantine", "dq_results", "reconciliation", "pipeline_runs"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    ensure_silver_tables(spark, names)
    ensure_ops_tables(spark, names)


def _run(task):
    return main(["--task", task, "--env", "dev", "--catalog", "spark_catalog", "--run-id", "t"])


def _day(offset):
    return date.fromordinal(FIRST.toordinal() + offset)


def _versions(spark, names, table):
    return spark.sql(f"DESCRIBE HISTORY {names.table('silver', table)}").count()


def test_simulation_fills_gaps_and_skips_rerun(spark, names):
    # A has 40 days; B misses day 4. The global range is 40 days, so 80 rows are expected.
    rows = [("CA_1", "A", _day(i), 3) for i in range(40)]
    rows += [("CA_1", "B", _day(i), 2) for i in range(40) if i != 4]
    sales = names.table("silver", "sales_daily")
    spark.createDataFrame(rows, SALES_COLUMNS).createOrReplaceTempView("hand_made_sales")
    spark.sql(
        f"INSERT INTO {sales} (store_id, item_id, sales_date, units_sold, _updated_ts) "
        "SELECT *, current_timestamp() FROM hand_made_sales"
    )

    _run("simulate_inventory")

    inventory = spark.table(names.table("silver", "sim_inventory_daily"))
    assert inventory.count() == 80
    assert inventory.where("data_source <> 'SIMULATED'").count() == 0
    filled = inventory.where(f"item_id = 'B' AND inventory_date = DATE'{_day(4)}'").first()
    assert filled["sold_units"] + filled["lost_sales_units"] == 0
    assert spark.table(names.table("silver", "sim_purchase_orders")).count() > 0

    before = [_versions(spark, names, t) for t in ("sim_inventory_daily", "sim_purchase_orders")]
    _run("simulate_inventory")
    assert [
        _versions(spark, names, t) for t in ("sim_inventory_daily", "sim_purchase_orders")
    ] == before

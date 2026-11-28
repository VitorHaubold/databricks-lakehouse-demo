import pytest

from stockout_radar.bronze import SOURCES
from stockout_radar.quality import ensure_ops_tables
from stockout_radar.silver import ensure_silver_tables
from stockout_radar.tasks import main

pytestmark = pytest.mark.spark

SILVER = (
    "sales_daily",
    "item_prices_weekly",
    "calendar_days",
    "weather_daily",
    "items",
    "stores",
    "sim_inventory_daily",
    "sim_purchase_orders",
)
OPS = ("quarantine", "dq_results", "reconciliation", "pipeline_runs")
# DAG order of the Python tasks. ingest_weather is skipped: the generator landed the weather JSON.
TASKS = (
    "bronze_m5",
    "silver_reference",
    "silver_sales_daily",
    "bronze_weather",
    "silver_weather_daily",
    "simulate_inventory",
    "reconcile",
)
BAD_ROWS = 3


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    for table in SILVER:
        spark.sql(f"DROP TABLE IF EXISTS {names.table('silver', table)}")
    for table in OPS:
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    for source in SOURCES.values():
        spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', source.table)}")
    ensure_silver_tables(spark, names)
    ensure_ops_tables(spark, names)


def _run_all(run_id, root, tmp_path):
    for task in TASKS:
        main(
            [
                "--task", task,
                "--env", "dev",
                "--catalog", "spark_catalog",
                "--run-id", run_id,
                "--landing-root", str(root),
                "--checkpoint-root", str(tmp_path / "checkpoints"),
                "--no-autoloader",
            ]
        )  # fmt: skip


def _snapshot(spark, names):
    """Row count, Delta version and a content hash (all columns) per table, plus quarantine."""
    state = {}
    tables = [names.table("silver", t) for t in SILVER]
    tables += [names.table("bronze", source.table) for source in SOURCES.values()]
    for table in tables:
        count, content = spark.sql(f"SELECT count(*), sum(hash(*)) FROM {table}").first()
        version = spark.sql(f"DESCRIBE HISTORY {table}").agg({"version": "max"}).first()[0]
        state[table] = (count, content, version)
    state["quarantine"] = spark.table(names.table("ops", "quarantine")).count()
    return state


def test_rerun_is_idempotent(spark, names, tmp_path, synthetic_with_bad_rows):
    root = synthetic_with_bad_rows(BAD_ROWS)

    _run_all("run-1", root, tmp_path)
    first = _snapshot(spark, names)
    assert first["quarantine"] == BAD_ROWS
    assert all(first[names.table("silver", t)][0] > 0 for t in SILVER)

    _run_all("run-2", root, tmp_path)
    second = _snapshot(spark, names)

    assert second == first

    reconciliation = spark.table(names.table("ops", "reconciliation"))
    assert reconciliation.where("NOT matches").count() == 0
    assert {row[0] for row in reconciliation.select("run_id").distinct().collect()} == {
        "run-1",
        "run-2",
    }

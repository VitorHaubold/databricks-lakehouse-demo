import logging

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from datamarts.stockout_risk import simulation
from datamarts.stockout_risk.tables import TABLES
from lakehouse.runtime import TaskContext, tracked
from lakehouse.silver import ensure_silver_tables

log = logging.getLogger(__name__)

SERIES = ["store_id", "item_id"]


def _complete_days(spark: SparkSession, sales_table: str) -> DataFrame:
    """Every series on every day from the first to the last sales date; missing days sold 0."""
    sales = spark.table(sales_table).select(*SERIES, "sales_date", "units_sold")
    days = (
        sales.agg(F.min("sales_date").alias("first"), F.max("sales_date").alias("last"))
        .select(F.explode(F.sequence("first", "last")).alias("sales_date"))
        .crossJoin(sales.select(*SERIES).distinct())
    )
    return days.join(sales, [*SERIES, "sales_date"], "left").select(
        *SERIES, "sales_date", F.coalesce("units_sold", F.lit(0)).alias("units_sold")
    )


def _up_to_date(spark: SparkSession, inventory: str, orders: str, sales: str) -> bool:
    """True when both sim tables have rows and were last written after the latest sales change."""
    if any(spark.table(table).isEmpty() for table in (inventory, orders)):
        return False
    written = spark.sql(f"DESCRIBE HISTORY {inventory} LIMIT 1").first()["timestamp"]
    changed = spark.table(sales).agg(F.max("_updated_ts")).first()[0]
    return changed is not None and written >= changed


def _simulate(ctx: TaskContext) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_silver_tables(spark, names, TABLES)
    sales = names.table("silver", "sales_daily")
    inventory = names.table("silver", "sim_inventory_daily")
    orders = names.table("silver", "sim_purchase_orders")
    if spark.table(sales).isEmpty():
        log.info("No sales loaded yet; nothing to simulate")
        return 0
    if _up_to_date(spark, inventory, orders, sales):
        log.info("No sales changed since the last simulation; keeping the simulated tables")
        return 0
    series = _complete_days(spark, sales).groupBy(*SERIES)
    params = simulation.SimParams()
    series.applyInPandas(
        lambda pdf: simulation.simulate_inventory(pdf, params), simulation.INVENTORY_SCHEMA
    ).write.insertInto(inventory, overwrite=True)
    series.applyInPandas(
        lambda pdf: simulation.simulate_purchase_orders(pdf, params),
        simulation.PURCHASE_ORDER_SCHEMA,
    ).write.insertInto(orders, overwrite=True)
    return spark.table(inventory).count()


def simulate_inventory_task(ctx: TaskContext) -> int:
    """Rewrite the two SIMULATED tables from `silver.sales_daily`; return the inventory rows.

    Returns 0 and writes nothing when no sales changed since the last simulation.
    """
    return tracked(ctx, "simulate_inventory", lambda: _simulate(ctx))

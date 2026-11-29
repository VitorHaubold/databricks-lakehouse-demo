from collections.abc import Callable

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from lakehouse.bronze import stream_to_bronze
from lakehouse.quality import ensure_ops_tables, record_reconciliation
from lakehouse.runtime import TaskContext, tracked
from lakehouse.silver import SilverStream, ensure_silver_tables, stream_to_silver
from sources.m5.bronze import SOURCES
from sources.m5.reconcile import reconcile_backfill
from sources.m5.rules import RULES
from sources.m5.tables import KEYS, TABLES
from sources.m5.transforms import (
    calendar_days,
    flag_known,
    item_prices_weekly,
    items,
    sales_from_feed,
    sales_from_wide,
    stores,
)

Build = Callable[[DataFrame, DataFrame], DataFrame]


def _bronze_stream(ctx: TaskContext, source_name: str) -> int:
    return stream_to_bronze(
        ctx.spark,
        SOURCES[source_name],
        ctx.names,
        autoloader=ctx.autoloader,
        landing_root=ctx.landing_root,
        checkpoint_root=ctx.checkpoint_root,
    )


def bronze_m5(ctx: TaskContext) -> int:
    """Load new M5 files into the four bronze tables; return the rows read."""
    return tracked(ctx, "bronze_m5", lambda: sum(_bronze_stream(ctx, name) for name in SOURCES))


def _flagged(ctx: TaskContext, build: Build) -> Callable[[DataFrame], DataFrame]:
    """`build(batch, calendar)` followed by `flag_known`, reading the lookups per batch.

    Only plain table names are captured: on serverless (Spark Connect) the transform runs on the
    server, where a session or DataFrame built by the caller is not usable.
    """
    calendar = ctx.names.table("silver", "calendar_days")
    items_table = ctx.names.table("silver", "items")
    stores_table = ctx.names.table("silver", "stores")

    def transform(batch: DataFrame) -> DataFrame:
        session = batch.sparkSession
        return flag_known(
            build(batch, session.table(calendar)),
            session.table(items_table),
            session.table(stores_table),
        )

    return transform


def _stream(bronze: str, target: str, transform: Callable[[DataFrame], DataFrame]) -> SilverStream:
    return SilverStream(bronze, target, transform, KEYS[target], RULES[target])


def _run(ctx: TaskContext, streams: list[SilverStream]) -> int:
    ensure_silver_tables(ctx.spark, ctx.names, TABLES)
    ensure_ops_tables(ctx.spark, ctx.names)
    return sum(
        stream_to_silver(
            ctx.spark, ctx.names, stream, ctx.run_id, checkpoint_root=ctx.checkpoint_root
        )
        for stream in streams
    )


def silver_reference(ctx: TaskContext) -> int:
    """Load calendar, items, stores and weekly prices into silver; return the rows checked."""
    streams = [
        _stream("m5_calendar", "calendar_days", calendar_days),
        _stream("m5_sales_wide", "items", items),
        _stream("m5_sales_wide", "stores", stores),
        _stream("m5_sell_prices", "item_prices_weekly", _flagged(ctx, item_prices_weekly)),
    ]
    return tracked(ctx, "silver_reference", lambda: _run(ctx, streams))


def silver_sales_daily(ctx: TaskContext) -> int:
    """Merge the backfill and then the weekly feed into `silver.sales_daily`."""
    streams = [
        _stream("m5_sales_wide", "sales_daily", _flagged(ctx, sales_from_wide)),
        _stream(
            "m5_sales_feed",
            "sales_daily",
            _flagged(ctx, lambda batch, _cal: sales_from_feed(batch)),
        ),
    ]
    return tracked(ctx, "silver_sales_daily", lambda: _run(ctx, streams))


def _reconcile(ctx: TaskContext) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_silver_tables(spark, names, TABLES)
    ensure_ops_tables(spark, names)
    quarantined = (
        spark.table(names.table("ops", "quarantine"))
        .where(
            (F.col("source_table") == "sales_daily")
            & (F.get_json_object("record_json", "$.record_source") == "legacy_backfill")
        )
        .count()
    )
    results = reconcile_backfill(
        spark.table(names.table("bronze", "m5_sales_wide")),
        spark.table(names.table("silver", "sales_daily")),
        quarantined,
    )
    record_reconciliation(spark, names, results, ctx.run_id)
    mismatched = [
        f"{r.check_name} (legacy {r.legacy_value}, lakehouse {r.lakehouse_value})"
        for r in results
        if not r.matches
    ]
    if mismatched:
        raise RuntimeError("Backfill reconciliation failed: " + "; ".join(mismatched))
    return len(results)


def reconcile(ctx: TaskContext) -> int:
    """Compare the legacy backfill with silver, record the checks and fail on a mismatch."""
    return tracked(ctx, "reconcile", lambda: _reconcile(ctx))

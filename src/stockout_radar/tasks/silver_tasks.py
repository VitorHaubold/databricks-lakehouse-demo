from collections.abc import Callable

from pyspark.sql import DataFrame

from stockout_radar.quality import ensure_ops_tables
from stockout_radar.silver import (
    SilverStream,
    calendar_days,
    ensure_silver_tables,
    flag_known,
    item_prices_weekly,
    items,
    sales_from_feed,
    sales_from_wide,
    stores,
    stream_to_silver,
    weather_daily,
)
from stockout_radar.tasks.context import TaskContext
from stockout_radar.tasks.runs import tracked

Build = Callable[[DataFrame, DataFrame], DataFrame]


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


def _run(ctx: TaskContext, streams: list[SilverStream]) -> int:
    ensure_silver_tables(ctx.spark, ctx.names)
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
        SilverStream("m5_calendar", "calendar_days", calendar_days),
        SilverStream("m5_sales_wide", "items", items),
        SilverStream("m5_sales_wide", "stores", stores),
        SilverStream("m5_sell_prices", "item_prices_weekly", _flagged(ctx, item_prices_weekly)),
    ]
    return tracked(ctx, "silver_reference", lambda: _run(ctx, streams))


def silver_sales_daily(ctx: TaskContext) -> int:
    """Merge the backfill and then the weekly feed into `silver.sales_daily`."""
    streams = [
        SilverStream("m5_sales_wide", "sales_daily", _flagged(ctx, sales_from_wide)),
        SilverStream(
            "m5_sales_feed",
            "sales_daily",
            _flagged(ctx, lambda batch, _cal: sales_from_feed(batch)),
        ),
    ]
    return tracked(ctx, "silver_sales_daily", lambda: _run(ctx, streams))


def silver_weather_daily(ctx: TaskContext) -> int:
    """Explode the Open-Meteo bronze rows into `silver.weather_daily`."""
    streams = [SilverStream("open_meteo_daily", "weather_daily", weather_daily)]
    return tracked(ctx, "silver_weather_daily", lambda: _run(ctx, streams))

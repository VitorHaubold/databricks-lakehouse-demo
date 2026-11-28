import re
from itertools import chain

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from stockout_radar.config import WEATHER_LOCATIONS

DAY_COLUMN = re.compile(r"d_\d+")


def _try_cast(column: str, sql_type: str) -> Column:
    """A bad string becomes NULL (and is quarantined by quality) instead of failing the batch."""
    return F.expr(f"try_cast({column} AS {sql_type})")


def _literal_map(pairs: dict[str, str]) -> Column:
    return F.create_map(*[F.lit(v) for v in chain.from_iterable(pairs.items())])


STATE_BY_LOCATION = {loc.location_id: loc.state_id for loc in WEATHER_LOCATIONS}
LOCATION_BY_STATE = {loc.state_id: loc.location_id for loc in WEATHER_LOCATIONS}


def calendar_days(bronze_calendar: DataFrame) -> DataFrame:
    return bronze_calendar.select(
        _try_cast("date", "DATE").alias("calendar_date"),
        F.col("d").alias("d_code"),
        _try_cast("wm_yr_wk", "INT").alias("wm_yr_wk"),
        F.col("weekday").alias("day_name"),
        "event_name_1",
        "event_type_1",
        "event_name_2",
        "event_type_2",
        (F.col("snap_CA") == "1").alias("is_snap_ca"),
        (F.col("snap_TX") == "1").alias("is_snap_tx"),
        (F.col("snap_WI") == "1").alias("is_snap_wi"),
        "_ingest_ts",
    )


def sales_from_wide(bronze_wide: DataFrame, calendar: DataFrame) -> DataFrame:
    """One row per store, item and day column; a day missing from the calendar gets a NULL date."""
    days = [c for c in bronze_wide.columns if DAY_COLUMN.fullmatch(c)]
    long = bronze_wide.unpivot(["store_id", "item_id", "_ingest_ts"], days, "d_code", "units")
    dates = F.broadcast(calendar.select("d_code", "calendar_date"))
    return long.join(dates, "d_code", "left").select(
        "store_id",
        "item_id",
        F.col("calendar_date").alias("sales_date"),
        _try_cast("units", "INT").alias("units_sold"),
        F.lit("legacy_backfill").alias("record_source"),
        "_ingest_ts",
    )


def sales_from_feed(bronze_feed: DataFrame) -> DataFrame:
    return bronze_feed.select(
        "store_id",
        "item_id",
        _try_cast("date", "DATE").alias("sales_date"),
        _try_cast("units", "INT").alias("units_sold"),
        F.lit("weekly_feed").alias("record_source"),
        "_ingest_ts",
    )


def item_prices_weekly(bronze_prices: DataFrame, calendar: DataFrame) -> DataFrame:
    """`week_start_date` is the first calendar day of the week; NULL when the week is unknown."""
    weeks = calendar.groupBy("wm_yr_wk").agg(F.min("calendar_date").alias("week_start_date"))
    prices = bronze_prices.select(
        "store_id",
        "item_id",
        _try_cast("wm_yr_wk", "INT").alias("wm_yr_wk"),
        _try_cast("sell_price", "DECIMAL(10,2)").alias("sell_price"),
        "_ingest_ts",
    )
    return prices.join(F.broadcast(weeks), "wm_yr_wk", "left").select(
        "store_id", "item_id", "wm_yr_wk", "week_start_date", "sell_price", "_ingest_ts"
    )


def weather_daily(bronze_weather: DataFrame) -> DataFrame:
    """One row per location and day of each response's daily arrays."""
    days = F.arrays_zip(
        F.col("daily.time").alias("time"),
        F.col("daily.temperature_2m_max").alias("temp_max_c"),
        F.col("daily.temperature_2m_min").alias("temp_min_c"),
        F.col("daily.precipitation_sum").alias("precipitation_mm"),
    )
    exploded = bronze_weather.select("location_id", "_ingest_ts", F.explode(days).alias("day"))
    return exploded.select(
        "location_id",
        _try_cast("day.time", "DATE").alias("weather_date"),
        _literal_map(STATE_BY_LOCATION)[F.col("location_id")].alias("state_id"),
        F.col("day.temp_max_c").alias("temp_max_c"),
        F.col("day.temp_min_c").alias("temp_min_c"),
        F.col("day.precipitation_mm").alias("precipitation_mm"),
        "_ingest_ts",
    )


def items(bronze_wide: DataFrame) -> DataFrame:
    return bronze_wide.groupBy("item_id", "dept_id", F.col("cat_id").alias("category_id")).agg(
        F.max("_ingest_ts").alias("_ingest_ts")
    )


def stores(bronze_wide: DataFrame) -> DataFrame:
    return (
        bronze_wide.groupBy("store_id", "state_id")
        .agg(F.max("_ingest_ts").alias("_ingest_ts"))
        .select(
            "store_id",
            "state_id",
            _literal_map(LOCATION_BY_STATE)[F.col("state_id")].alias("weather_location_id"),
            "_ingest_ts",
        )
    )


def flag_known(df: DataFrame, items: DataFrame, stores: DataFrame) -> DataFrame:
    """Add BOOLEAN `_is_known_store` and `_is_known_item`: FALSE (never NULL) without a match."""
    known_items = items.select("item_id").distinct().withColumn("_item_match", F.lit(True))
    known_stores = stores.select("store_id").distinct().withColumn("_store_match", F.lit(True))
    return (
        df.join(F.broadcast(known_stores), "store_id", "left")
        .join(F.broadcast(known_items), "item_id", "left")
        .withColumn("_is_known_store", F.coalesce(F.col("_store_match"), F.lit(False)))
        .withColumn("_is_known_item", F.coalesce(F.col("_item_match"), F.lit(False)))
        .select(*df.columns, "_is_known_store", "_is_known_item")
    )

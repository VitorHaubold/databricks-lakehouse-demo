from pyspark.sql.types import StringType, StructField, StructType

from lakehouse.bronze import BronzeSource

FIRST_DAY = 1184  # d_1184 is HISTORY_START
LAST_WIDE_DAY = 1885  # d_1885 is BACKFILL_END


def _strings(*names: str) -> StructType:
    """A CSV schema where every column lands as a string (decision A8)."""
    return StructType([StructField(name, StringType()) for name in names])


_WIDE_IDS = ("id", "item_id", "dept_id", "cat_id", "store_id", "state_id")

# In load order: bronze_m5 streams them one after the other.
SOURCES: dict[str, BronzeSource] = {
    "m5_sales_wide": BronzeSource(
        "m5_sales_wide",
        "m5",
        "sales_wide",
        "csv",
        _strings(*_WIDE_IDS, *(f"d_{n}" for n in range(FIRST_DAY, LAST_WIDE_DAY + 1))),
    ),
    "m5_sales_feed": BronzeSource(
        "m5_sales_feed",
        "m5",
        "sales_feed",
        "csv",
        _strings("store_id", "item_id", "date", "units", "week"),
        partition_columns=("week",),
    ),
    "m5_calendar": BronzeSource(
        "m5_calendar",
        "m5",
        "calendar",
        "csv",
        _strings(
            "date",
            "wm_yr_wk",
            "weekday",
            "wday",
            "month",
            "year",
            "d",
            "event_name_1",
            "event_type_1",
            "event_name_2",
            "event_type_2",
            "snap_CA",
            "snap_TX",
            "snap_WI",
        ),
    ),
    "m5_sell_prices": BronzeSource(
        "m5_sell_prices",
        "m5",
        "sell_prices",
        "csv",
        _strings("store_id", "item_id", "wm_yr_wk", "sell_price"),
    ),
}

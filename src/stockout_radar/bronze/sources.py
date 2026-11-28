from dataclasses import dataclass

from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    StringType,
    StructField,
    StructType,
)

FIRST_DAY = 1184  # d_1184 is HISTORY_START
LAST_WIDE_DAY = 1885  # d_1885 is BACKFILL_END


def _strings(*names: str) -> StructType:
    """A CSV schema where every column lands as a string (decision A8)."""
    return StructType([StructField(name, StringType()) for name in names])


def _weather_schema() -> StructType:
    """Only the keys bronze keeps; other top-level keys of the API response are ignored."""
    daily = StructType(
        [
            StructField("time", ArrayType(StringType())),
            StructField("temperature_2m_max", ArrayType(DoubleType())),
            StructField("temperature_2m_min", ArrayType(DoubleType())),
            StructField("precipitation_sum", ArrayType(DoubleType())),
        ]
    )
    return StructType(
        [
            StructField("latitude", DoubleType()),
            StructField("longitude", DoubleType()),
            StructField("timezone", StringType()),
            StructField("daily", daily),
        ]
    )


@dataclass(frozen=True)
class BronzeSource:
    """One landing folder and the bronze table it feeds.

    `volume` is a volume of the landing schema and `subdir` a folder inside it.
    `partition_columns` are Hive-style `key=value` folders whose value is kept as a string column.
    """

    table: str
    volume: str
    subdir: str
    fmt: str
    schema: StructType
    partition_columns: tuple[str, ...] = ()


_WIDE_IDS = ("id", "item_id", "dept_id", "cat_id", "store_id", "state_id")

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
    "open_meteo_daily": BronzeSource(
        "open_meteo_daily", "open_meteo", "daily", "json", _weather_schema()
    ),
}

M5_SOURCES = ("m5_sales_wide", "m5_sales_feed", "m5_calendar", "m5_sell_prices")

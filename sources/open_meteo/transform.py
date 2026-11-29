from itertools import chain

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from lakehouse.config import WEATHER_LOCATIONS

STATE_BY_LOCATION = {loc.location_id: loc.state_id for loc in WEATHER_LOCATIONS}


def _literal_map(pairs: dict[str, str]) -> Column:
    return F.create_map(*[F.lit(v) for v in chain.from_iterable(pairs.items())])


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
        # A bad date becomes NULL (and is quarantined by quality) instead of failing the batch.
        F.expr("try_cast(day.time AS DATE)").alias("weather_date"),
        _literal_map(STATE_BY_LOCATION)[F.col("location_id")].alias("state_id"),
        F.col("day.temp_max_c").alias("temp_max_c"),
        F.col("day.temp_min_c").alias("temp_min_c"),
        F.col("day.precipitation_mm").alias("precipitation_mm"),
        "_ingest_ts",
    )

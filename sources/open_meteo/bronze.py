from pyspark.sql.types import ArrayType, DoubleType, StringType, StructField, StructType

from lakehouse.bronze import BronzeSource

LOCATION_PATTERN = "/daily/([^/]+)/"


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


SOURCES: dict[str, BronzeSource] = {
    "open_meteo_daily": BronzeSource(
        "open_meteo_daily",
        "open_meteo",
        "daily",
        "json",
        _weather_schema(),
        path_column=("location_id", LOCATION_PATTERN),
    ),
}

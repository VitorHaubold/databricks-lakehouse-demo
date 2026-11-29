from collections.abc import Callable

from lakehouse.runtime import TaskContext
from sources.open_meteo.bronze import SOURCES
from sources.open_meteo.client import IngestError, build_url, fetch_json, last_date
from sources.open_meteo.declared import DECLARED
from sources.open_meteo.rules import RULES
from sources.open_meteo.tables import KEYS, TABLES
from sources.open_meteo.tasks import bronze_weather, ingest_weather, silver_weather_daily
from sources.open_meteo.transform import weather_daily
from sources.open_meteo.windows import DateWindow, landing_file, next_windows

TASKS: dict[str, Callable[[TaskContext], int]] = {
    "ingest_weather": ingest_weather,
    "bronze_weather": bronze_weather,
    "silver_weather_daily": silver_weather_daily,
}

__all__ = [
    "DECLARED",
    "KEYS",
    "RULES",
    "SOURCES",
    "TABLES",
    "TASKS",
    "DateWindow",
    "IngestError",
    "build_url",
    "fetch_json",
    "ingest_weather",
    "landing_file",
    "last_date",
    "next_windows",
    "weather_daily",
]

import json
import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import requests

from lakehouse.bronze import stream_to_bronze
from lakehouse.config import WEATHER_LOCATIONS, WeatherLocation
from lakehouse.quality import ensure_ops_tables
from lakehouse.runtime import TaskContext, tracked
from lakehouse.silver import SilverStream, ensure_silver_tables, stream_to_silver
from sources.open_meteo.bronze import SOURCES
from sources.open_meteo.client import build_url, fetch_json, last_date
from sources.open_meteo.rules import RULES
from sources.open_meteo.tables import KEYS, TABLES
from sources.open_meteo.transform import weather_daily
from sources.open_meteo.windows import DateWindow, landing_file, next_windows

log = logging.getLogger(__name__)

SOURCE_NAME = "open_meteo"
CREATE_WATERMARKS = """
CREATE TABLE IF NOT EXISTS {table} (
    source_name STRING COMMENT 'Where the data comes from, e.g. open_meteo',
    location_id STRING COMMENT 'Weather location id',
    last_loaded_date DATE COMMENT 'Last day whose file is in the landing volume',
    updated_ts TIMESTAMP COMMENT 'When the watermark last moved'
) USING DELTA
COMMENT 'Per source and location: how far ingestion has loaded'
"""
MERGE_WATERMARK = """
MERGE INTO {table} AS t
USING (
    SELECT '{source}' AS source_name, '{location}' AS location_id,
           DATE'{loaded}' AS last_loaded_date, current_timestamp() AS updated_ts
) AS s
ON t.source_name = s.source_name AND t.location_id = s.location_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
"""


def _latest_sales_date(ctx: TaskContext) -> date | None:
    table = ctx.names.table("silver", "sales_daily")
    if not ctx.spark.catalog.tableExists(table):
        return None
    return ctx.spark.sql(f"SELECT max(sales_date) FROM {table}").first()[0]


def _watermark(ctx: TaskContext, table: str, location_id: str) -> date | None:
    # Values are repo constants and ISO dates, never user input, so they are formatted in:
    # named parameters (`args=`) are lost by Delta's session extension in local tests.
    row = ctx.spark.sql(
        f"SELECT last_loaded_date FROM {table} "
        f"WHERE source_name = '{SOURCE_NAME}' AND location_id = '{location_id}'"
    ).first()
    return row[0] if row else None


def _advance(ctx: TaskContext, table: str, location_id: str, loaded: date) -> None:
    ctx.spark.sql(
        MERGE_WATERMARK.format(
            table=table, source=SOURCE_NAME, location=location_id, loaded=loaded.isoformat()
        )
    )


def _landing_dir(ctx: TaskContext) -> Path:
    if ctx.landing_root:
        return Path(ctx.landing_root) / SOURCE_NAME
    return Path(ctx.names.volume("landing", SOURCE_NAME))


def _load_window(
    ctx: TaskContext, location: WeatherLocation, window: DateWindow, get: Callable[..., Any]
) -> None:
    payload = fetch_json(build_url(location, window), get=get)
    last_date(payload)  # raises IngestError when the payload is unusable
    target = _landing_dir(ctx) / landing_file(location.location_id, window)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload))


def _ingest(ctx: TaskContext, get: Callable[..., Any]) -> int:
    upper = _latest_sales_date(ctx)
    if upper is None:
        log.info("No sales loaded yet; nothing to fetch")
        return 0
    table = ctx.names.table("ops", "ingest_watermarks")
    ctx.spark.sql(CREATE_WATERMARKS.format(table=table))
    files = 0
    for location in WEATHER_LOCATIONS:
        last_loaded = _watermark(ctx, table, location.location_id)
        for window in next_windows(last_loaded, upper):
            _load_window(ctx, location, window, get)
            _advance(ctx, table, location.location_id, window.end)
            files += 1
    return files


def ingest_weather(ctx: TaskContext, get: Callable[..., Any] = requests.get) -> int:
    """Fetch weather up to the latest loaded sales date into the landing volume.

    Returns the number of files written. The watermark moves after each file, so a failure
    keeps the progress made before it and the failed window is fetched again next run.
    """
    return tracked(ctx, "ingest_weather", lambda: _ingest(ctx, get))


def bronze_weather(ctx: TaskContext) -> int:
    """Load new Open-Meteo files into bronze; return the rows read (one per file)."""
    return tracked(
        ctx,
        "bronze_weather",
        lambda: stream_to_bronze(
            ctx.spark,
            SOURCES["open_meteo_daily"],
            ctx.names,
            autoloader=ctx.autoloader,
            landing_root=ctx.landing_root,
            checkpoint_root=ctx.checkpoint_root,
        ),
    )


def _silver_weather(ctx: TaskContext) -> int:
    ensure_silver_tables(ctx.spark, ctx.names, TABLES)
    ensure_ops_tables(ctx.spark, ctx.names)
    stream = SilverStream(
        "open_meteo_daily",
        "weather_daily",
        weather_daily,
        KEYS["weather_daily"],
        RULES["weather_daily"],
    )
    return stream_to_silver(
        ctx.spark, ctx.names, stream, ctx.run_id, checkpoint_root=ctx.checkpoint_root
    )


def silver_weather_daily(ctx: TaskContext) -> int:
    """Explode the Open-Meteo bronze rows into `silver.weather_daily`."""
    return tracked(ctx, "silver_weather_daily", lambda: _silver_weather(ctx))

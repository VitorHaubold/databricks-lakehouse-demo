import json
from datetime import date, datetime

import pytest
from pipeline_parts import KEYS, RULES, SOURCES, ensure_all_silver_tables

from lakehouse.bronze import stream_to_bronze
from lakehouse.quality import ensure_ops_tables
from lakehouse.silver import SilverStream, merge, stream_to_silver
from sources.m5 import (
    calendar_days,
    flag_known,
    items,
    sales_from_feed,
    sales_from_wide,
    stores,
)
from sources.open_meteo import weather_daily

pytestmark = pytest.mark.spark

SILVER = (
    "sales_daily",
    "item_prices_weekly",
    "calendar_days",
    "weather_daily",
    "items",
    "stores",
    "sim_inventory_daily",
    "sim_purchase_orders",
)
SALES_UPDATES = (
    "store_id STRING, item_id STRING, sales_date DATE, units_sold INT, record_source STRING, "
    "_ingest_ts TIMESTAMP, _source_file STRING, _is_known_store BOOLEAN, _is_known_item BOOLEAN"
)
DAY = date(2016, 4, 1)
EARLY = datetime(2026, 1, 1, 8, 0)
LATE = datetime(2026, 1, 8, 8, 0)


@pytest.fixture(autouse=True)
def empty_tables(spark, names):
    for table in SILVER:
        spark.sql(f"DROP TABLE IF EXISTS {names.table('silver', table)}")
    for table in ("quarantine", "dq_results", "reconciliation"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', table)}")
    for source in SOURCES.values():
        spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', source.table)}")
    ensure_all_silver_tables(spark, names)
    ensure_ops_tables(spark, names)


def _bronze(spark, names, tmp_path, root, *sources):
    for name in sources:
        stream_to_bronze(
            spark,
            SOURCES[name],
            names,
            autoloader=False,
            landing_root=str(root),
            checkpoint_root=str(tmp_path / "bronze_checkpoints"),
        )


def _silver(spark, names, tmp_path, bronze_table, target, transform):
    return stream_to_silver(
        spark,
        names,
        SilverStream(bronze_table, target, transform, KEYS[target], RULES[target]),
        "run-1",
        checkpoint_root=str(tmp_path / "silver_checkpoints"),
    )


def _with_known(names, transform):
    """A batch transform followed by flag_known against the silver reference tables."""

    def run(batch):
        session = batch.sparkSession
        return flag_known(
            transform(batch, session),
            session.table(names.table("silver", "items")),
            session.table(names.table("silver", "stores")),
        )

    return run


def _load_reference(spark, names, tmp_path, root):
    _bronze(spark, names, tmp_path, root, "m5_calendar", "m5_sales_wide", "m5_sales_feed")
    _silver(spark, names, tmp_path, "m5_calendar", "calendar_days", calendar_days)
    _silver(spark, names, tmp_path, "m5_sales_wide", "items", items)
    _silver(spark, names, tmp_path, "m5_sales_wide", "stores", stores)


def _table(spark, names, table):
    return spark.table(names.table("silver", table))


def _versions(spark, names, table) -> int:
    return spark.sql(f"DESCRIBE HISTORY {names.table('silver', table)}").count()


def test_unpivot_rows_equal_series_times_days(spark, names, tmp_path, synthetic_root):
    _load_reference(spark, names, tmp_path, synthetic_root)
    calendar = names.table("silver", "calendar_days")
    wide = _with_known(names, lambda b, s: sales_from_wide(b, s.table(calendar)))

    read = _silver(spark, names, tmp_path, "m5_sales_wide", "sales_daily", wide)

    sales = _table(spark, names, "sales_daily")
    assert read == 2 * 3 * 702
    assert sales.count() == 2 * 3 * 702
    assert sales.where("record_source = 'legacy_backfill'").count() == 2 * 3 * 702
    assert sales.where("sales_date IS NULL OR units_sold IS NULL").count() == 0
    assert _table(spark, names, "items").count() == 3
    assert {r["weather_location_id"] for r in _table(spark, names, "stores").collect()} == {
        "los_angeles",
        "houston",
    }


def _sales(spark, rows):
    return spark.createDataFrame(rows, SALES_UPDATES)


def _row(item, units, source, ingest_ts):
    return ("CA_1", item, DAY, units, source, ingest_ts, "file.csv", True, True)


def test_feed_overrides_backfill_and_dedupes(spark, names):
    target = names.table("silver", "sales_daily")
    keys = KEYS["sales_daily"]
    merge(spark, target, _sales(spark, [_row("A", 4, "legacy_backfill", EARLY)]), keys)

    feed = [
        _row("A", 9, "weekly_feed", LATE),
        _row("B", 1, "weekly_feed", EARLY),
        _row("B", 2, "weekly_feed", LATE),
    ]
    merge(spark, target, _sales(spark, feed), keys)

    rows = {r["item_id"]: r for r in spark.table(target).collect()}
    assert len(rows) == 2
    assert (rows["A"]["units_sold"], rows["A"]["record_source"]) == (9, "weekly_feed")
    assert rows["B"]["units_sold"] == 2
    assert "_ingest_ts" not in spark.table(target).columns
    assert rows["A"]["_updated_ts"] is not None


def test_merge_skips_unchanged_rows(spark, names):
    target = names.table("silver", "sales_daily")
    keys = KEYS["sales_daily"]
    rows = [_row("A", 4, "legacy_backfill", EARLY), _row("B", 5, "legacy_backfill", EARLY)]
    merge(spark, target, _sales(spark, rows), keys)
    before = _versions(spark, names, "sales_daily")
    stamps = {r["item_id"]: r["_updated_ts"] for r in spark.table(target).collect()}

    merge(spark, target, _sales(spark, rows), keys)

    assert _versions(spark, names, "sales_daily") == before
    assert {r["item_id"]: r["_updated_ts"] for r in spark.table(target).collect()} == stamps


def test_bad_rows_quarantined(spark, names, tmp_path, synthetic_bad_root):
    _load_reference(spark, names, tmp_path, synthetic_bad_root)
    feed = _with_known(names, lambda b, s: sales_from_feed(b))
    feed_rows = spark.table(names.table("bronze", "m5_sales_feed")).count()

    first = _silver(spark, names, tmp_path, "m5_sales_feed", "sales_daily", feed)
    second = _silver(spark, names, tmp_path, "m5_sales_feed", "sales_daily", feed)

    quarantine = spark.table(names.table("ops", "quarantine")).where("source_table = 'sales_daily'")
    assert quarantine.count() == 5
    assert first == feed_rows
    assert second == 0
    sales = _table(spark, names, "sales_daily")
    assert sales.count() == feed_rows - 5
    assert sales.where("units_sold < 0 OR store_id = 'ZZ_9' OR item_id IS NULL").count() == 0
    assert sales.where("record_source <> 'weekly_feed'").count() == 0


def test_weather_explodes_one_row_per_day(spark, names, tmp_path, synthetic_root):
    _bronze(spark, names, tmp_path, synthetic_root, "open_meteo_daily")
    files = list((synthetic_root / "open_meteo" / "daily").rglob("*.json"))
    days = sum(len(json.loads(f.read_text())["daily"]["time"]) for f in files)

    read = _silver(spark, names, tmp_path, "open_meteo_daily", "weather_daily", weather_daily)

    weather = _table(spark, names, "weather_daily")
    assert read == days
    assert weather.count() == days
    assert weather.select("location_id", "weather_date").distinct().count() == days
    pairs = weather.select("location_id", "state_id").distinct().collect()
    assert {(r["location_id"], r["state_id"]) for r in pairs} == {
        ("los_angeles", "CA"),
        ("houston", "TX"),
    }
    assert weather.where("temp_max_c IS NULL OR precipitation_mm IS NULL").count() == 0


def test_missing_bronze_table_reads_zero_rows(spark, names, tmp_path):
    # Bronze skips a landing folder that doesn't exist yet (no weekly file before the first
    # replay), so its table is missing too; silver must report 0 rows, not fail.
    read = _silver(spark, names, tmp_path, "m5_sales_feed", "sales_daily", sales_from_feed)

    assert read == 0
    assert _table(spark, names, "sales_daily").count() == 0

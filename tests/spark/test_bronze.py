import shutil
from pathlib import Path

import pytest
from pipeline_parts import M5_SOURCES, SOURCES
from pyspark.sql.types import StringType

from lakehouse.bronze import stream_to_bronze

pytestmark = pytest.mark.spark


@pytest.fixture(autouse=True)
def empty_bronze(spark, names):
    for source in SOURCES.values():
        spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', source.table)}")


def _load(spark, names, tmp_path, name, landing_root):
    return stream_to_bronze(
        spark,
        SOURCES[name],
        names,
        autoloader=False,
        landing_root=str(landing_root),
        checkpoint_root=str(tmp_path / "checkpoints"),
    )


def _count(spark, names, name) -> int:
    return spark.table(names.table("bronze", name)).count()


def _csv_data_rows(folder: Path) -> int:
    return sum(len(path.read_text().splitlines()) - 1 for path in folder.rglob("*.csv"))


def test_bronze_counts_equal_file_rows(spark, names, tmp_path, synthetic_root):
    for name in (*M5_SOURCES, "open_meteo_daily"):
        source = SOURCES[name]
        read = _load(spark, names, tmp_path, name, synthetic_root)
        folder = synthetic_root / source.volume / source.subdir
        expected = (
            len(list(folder.rglob("*.json"))) if source.fmt == "json" else _csv_data_rows(folder)
        )
        assert read == expected
        assert _count(spark, names, name) == expected


def test_rerun_ingests_zero_rows(spark, names, tmp_path, synthetic_root):
    first = _load(spark, names, tmp_path, "m5_calendar", synthetic_root)
    second = _load(spark, names, tmp_path, "m5_calendar", synthetic_root)
    assert first > 0
    assert second == 0
    assert _count(spark, names, "m5_calendar") == first


def test_new_file_ingests_only_that_file(spark, names, tmp_path, synthetic_root):
    feed = synthetic_root / "m5" / "sales_feed"
    landing = tmp_path / "landing"
    shutil.copytree(feed / "week=1", landing / "m5" / "sales_feed" / "week=1")
    week_1 = _load(spark, names, tmp_path, "m5_sales_feed", landing)

    shutil.copytree(feed / "week=2", landing / "m5" / "sales_feed" / "week=2")
    week_2 = _load(spark, names, tmp_path, "m5_sales_feed", landing)

    assert week_1 == _csv_data_rows(feed / "week=1")
    assert week_2 == _csv_data_rows(feed / "week=2")
    table = spark.table(names.table("bronze", "m5_sales_feed"))
    assert {row["week"] for row in table.select("week").distinct().collect()} == {"1", "2"}


def test_missing_landing_folder_creates_empty_table(spark, names, tmp_path, synthetic_root):
    # Downstream SQL (comments, tags) reads every bronze table, even before the first weekly file.
    _load(spark, names, tmp_path / "direct", "m5_sales_feed", synthetic_root)
    table = names.table("bronze", "m5_sales_feed")
    filled = [(f.name, f.dataType) for f in spark.table(table).schema]
    spark.sql(f"DROP TABLE {table}")

    landing = tmp_path / "landing"
    landing.mkdir()
    assert _load(spark, names, tmp_path, "m5_sales_feed", landing) == 0
    assert _count(spark, names, "m5_sales_feed") == 0
    assert [(f.name, f.dataType) for f in spark.table(table).schema] == filled

    feed = synthetic_root / "m5" / "sales_feed"
    shutil.copytree(feed / "week=1", landing / "m5" / "sales_feed" / "week=1")
    week_1 = _load(spark, names, tmp_path, "m5_sales_feed", landing)
    assert week_1 == _csv_data_rows(feed / "week=1")


def test_weather_location_from_path(spark, names, tmp_path, synthetic_root):
    _load(spark, names, tmp_path, "open_meteo_daily", synthetic_root)
    rows = spark.table(names.table("bronze", "open_meteo_daily")).collect()
    folders = {path.name for path in (synthetic_root / "open_meteo" / "daily").iterdir()}
    assert folders
    assert {row["location_id"] for row in rows} == folders
    for row in rows:
        assert f"/daily/{row['location_id']}/" in row["_source_file"]
        assert len(row["daily"]["time"]) == len(row["daily"]["temperature_2m_max"])


def test_all_values_land_as_strings(spark, names, tmp_path, synthetic_root):
    _load(spark, names, tmp_path, "m5_sales_wide", synthetic_root)
    schema = spark.table(names.table("bronze", "m5_sales_wide")).schema
    day_types = {f.dataType for f in schema if f.name.startswith("d_")}
    assert day_types == {StringType()}
    assert {"_ingest_ts", "_source_file", "_rescued_data"} <= set(schema.fieldNames())

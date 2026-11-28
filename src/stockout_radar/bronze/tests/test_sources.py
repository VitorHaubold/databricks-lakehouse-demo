from stockout_radar.bronze import M5_SOURCES, SOURCES, stream_to_bronze
from stockout_radar.config import Names


def test_sales_wide_schema_has_702_day_columns():
    names = SOURCES["m5_sales_wide"].schema.fieldNames()
    day_columns = [name for name in names if name.startswith("d_")]
    assert len(day_columns) == 702
    assert day_columns[0] == "d_1184"
    assert day_columns[-1] == "d_1885"
    assert len(names) - len(day_columns) == 6


def test_every_source_has_a_volume_from_naming():
    assert {source.volume for source in SOURCES.values()} == {"m5", "open_meteo"}
    assert all(SOURCES[name].volume == "m5" for name in M5_SOURCES)


def test_missing_landing_folder_reads_zero_rows(tmp_path):
    # No Spark needed: the folder check happens before any read.
    rows = stream_to_bronze(
        None,
        SOURCES["m5_sales_feed"],
        Names("dev_supply_chain"),
        landing_root=str(tmp_path),
        checkpoint_root=str(tmp_path / "checkpoints"),
    )
    assert rows == 0

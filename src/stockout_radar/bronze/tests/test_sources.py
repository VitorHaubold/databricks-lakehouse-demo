from stockout_radar.bronze import M5_SOURCES, SOURCES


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

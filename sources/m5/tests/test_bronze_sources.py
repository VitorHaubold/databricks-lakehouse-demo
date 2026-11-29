from sources.m5 import SOURCES


def test_sales_wide_schema_has_702_day_columns():
    names = SOURCES["m5_sales_wide"].schema.fieldNames()
    day_columns = [name for name in names if name.startswith("d_")]
    assert len(day_columns) == 702
    assert day_columns[0] == "d_1184"
    assert day_columns[-1] == "d_1885"
    assert len(names) - len(day_columns) == 6

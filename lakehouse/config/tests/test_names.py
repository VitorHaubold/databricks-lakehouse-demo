import pytest

from lakehouse.config import STATE_NAMES, WEATHER_LOCATIONS, Names, catalog_for


def test_catalog_per_environment():
    assert catalog_for("prod") == "prod_supply_chain"
    with pytest.raises(ValueError):
        catalog_for("test")


def test_fully_qualified_names():
    n = Names("dev_supply_chain")
    assert (
        n.table("stockout_risk", "fact_stockout_risk")
        == "dev_supply_chain.stockout_risk.fact_stockout_risk"
    )
    assert n.table("conformed", "dim_store") == "dev_supply_chain.conformed.dim_store"
    assert n.volume("landing", "m5") == "/Volumes/dev_supply_chain/landing/m5"
    assert (
        n.checkpoint("m5_sales_feed") == "/Volumes/dev_supply_chain/ops/checkpoints/m5_sales_feed"
    )
    with pytest.raises(ValueError):
        n.schema("gold")


def test_schema_name():
    assert Names("x").schema("silver") == "x.silver"


def test_every_state_has_one_weather_location():
    assert sorted(loc.state_id for loc in WEATHER_LOCATIONS) == sorted(STATE_NAMES)

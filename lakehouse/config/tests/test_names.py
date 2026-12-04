import pytest

from lakehouse.config import BASE_SCHEMAS, Names, catalog_for


def test_catalog_per_environment_and_domain():
    assert catalog_for("staging", "acme") == "staging_acme"
    assert catalog_for("dev", "acme_eu") == "dev_acme_eu"
    with pytest.raises(ValueError):
        catalog_for("test", "acme")


@pytest.mark.parametrize("domain", ["", "Acme", "a.b", "a b"])
def test_catalog_needs_a_valid_domain(domain):
    with pytest.raises(ValueError, match="domain"):
        catalog_for("dev", domain)


def test_fully_qualified_names():
    n = Names("dev_acme")
    assert n.table("fuel_prices", "fact_price") == "dev_acme.fuel_prices.fact_price"
    assert n.table("conformed", "dim_store") == "dev_acme.conformed.dim_store"
    assert n.volume("landing", "fuel") == "/Volumes/dev_acme/landing/fuel"
    assert n.checkpoint("price_feed") == "/Volumes/dev_acme/ops/checkpoints/price_feed"


def test_schema_name():
    assert Names("x").schema("silver") == "x.silver"


def test_a_new_mart_schema_needs_no_edit_here():
    names = Names("x")
    for schema in (*BASE_SCHEMAS, "logistics_cost", "mart2"):
        assert names.schema(schema) == f"x.{schema}"


@pytest.mark.parametrize("schema", ["", "Silver", "a.b", "has space", "_x", "2mart", "a-b"])
def test_an_invalid_schema_name_raises(schema):
    with pytest.raises(ValueError, match="Invalid schema"):
        Names("x").schema(schema)
    with pytest.raises(ValueError):
        Names("x").volume(schema, "v")

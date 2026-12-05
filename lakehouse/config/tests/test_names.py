import re
from pathlib import Path

import pytest

from lakehouse.config import (
    KINDS,
    LAYERS,
    bundle_namespaces,
    bundle_resolve,
    catalog,
    kind_parameters,
    namespaces,
    ops_names,
    resolve,
    table_id,
)

PLATFORM = Path(__file__).resolve().parents[2]
# An env or layer catalog literal: a layer suffix right after an environment name, a closing
# brace (`{env}_silver`, `${var.env}_gold`) or the f-string name of an env variable.
LAYER_LITERAL = re.compile(r"(?:dev|staging|prod|\}|\benv)_(?:bronze|silver|gold|ops)\b")


def test_catalog_names():
    assert LAYERS == ("bronze", "silver", "gold", "ops")
    assert catalog("dev", "silver") == "dev_silver"
    with pytest.raises(ValueError):
        catalog("test", "silver")
    with pytest.raises(ValueError):
        catalog("dev", "landing")


def test_namespaces_by_kind():
    args = ("prod", "acme", "fuel_prices")
    assert namespaces(*args, "source") == {
        "bronze": "prod_bronze.fuel_prices",
        "silver": "prod_silver.acme",
        "ops": "prod_ops.acme",
        "landing": "/Volumes/prod_bronze/fuel_prices/landing",
    }
    assert namespaces(*args, "conformed") == {
        "silver": "prod_silver.acme",
        "conformed": "prod_gold.acme",
        "ops": "prod_ops.acme",
    }
    assert namespaces(*args, "mart") == {
        "silver": "prod_silver.acme",
        "conformed": "prod_gold.acme",
        "gold": "prod_gold.fuel_prices",
        "ops": "prod_ops.acme",
    }


def test_bundle_namespaces_use_the_bundle_variables():
    assert bundle_namespaces("fuel_prices", "mart") == {
        "silver": "${var.env}_silver.${var.domain}",
        "conformed": "${var.env}_gold.${var.domain}",
        "gold": "${var.env}_gold.fuel_prices",
        "ops": "${var.env}_ops.${var.domain}",
    }


def test_unknown_kind_raises():
    with pytest.raises(ValueError, match="kind"):
        namespaces("dev", "acme", "job", "view")


@pytest.mark.parametrize("domain", ["", "Acme", "a.b", "a b"])
def test_a_domain_or_job_must_be_a_valid_name(domain):
    with pytest.raises(ValueError):
        namespaces("dev", domain, "job", "mart")
    with pytest.raises(ValueError):
        namespaces("dev", "acme", domain, "mart")


def test_kind_parameters_are_the_namespace_keys():
    assert KINDS == ("source", "conformed", "mart")
    for kind in KINDS:
        assert kind_parameters(kind) == tuple(namespaces("dev", "acme", "job", kind))
    with pytest.raises(ValueError, match="kind"):
        kind_parameters("gold")


def test_table_id_of_a_parameter_and_a_table():
    assert table_id("silver", "fuel", "items") == "silver.items"
    assert table_id("conformed", "fuel", "dim") == "conformed.dim"
    assert table_id("ops", "fuel", "runs") == "ops.runs"
    assert table_id("bronze", "fuel", "raw") == "bronze.fuel.raw"
    assert table_id("gold", "risk", "fact") == "gold.risk.fact"
    for parameter in ("landing", "catalog"):
        with pytest.raises(ValueError, match=parameter):
            table_id(parameter, "fuel", "t")
    with pytest.raises(ValueError):
        table_id("silver", "fuel", "Bad")


def test_ops_names_and_checkpoint_path():
    ops = ops_names("prod", "acme")
    assert ops.table("pipeline_runs") == "prod_ops.acme.pipeline_runs"
    assert ops.volume("checkpoints") == "/Volumes/prod_ops/acme/checkpoints"
    assert ops.checkpoint("feed") == "/Volumes/prod_ops/acme/checkpoints/feed"


def test_resolve_a_table_id():
    assert resolve("dev", "acme", "silver.items") == "dev_silver.acme.items"
    assert resolve("dev", "acme", "conformed.dim") == "dev_gold.acme.dim"
    assert resolve("dev", "acme", "ops.runs") == "dev_ops.acme.runs"
    assert resolve("dev", "acme", "bronze.fuel.raw") == "dev_bronze.fuel.raw"
    assert resolve("dev", "acme", "gold.mart.fact") == "dev_gold.mart.fact"
    for bad in ("items", "silver.a.b", "landing.x", "bronze.x", "Silver.x"):
        with pytest.raises(ValueError):
            resolve("dev", "acme", bad)


def test_bundle_resolve_uses_the_bundle_variables():
    assert bundle_resolve("silver.items") == "${var.env}_silver.${var.domain}.items"
    assert bundle_resolve("conformed.dim") == "${var.env}_gold.${var.domain}.dim"
    assert bundle_resolve("gold.mart.fact") == "${var.env}_gold.mart.fact"
    with pytest.raises(ValueError):
        bundle_resolve("silver")


def test_no_layer_catalog_literals_outside_config():
    """No file of `lakehouse/` outside `config/` spells an env/layer catalog: a layer suffix
    after `dev`, `staging`, `prod`, `}` or `env` (`dev_silver`, `{env}_gold`, `${var.env}_ops`)."""
    found = [
        f"{path.relative_to(PLATFORM)}:{n}"
        for path in PLATFORM.rglob("*.py")
        if "config" not in path.relative_to(PLATFORM).parts[:1] and "tests" not in path.parts
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if LAYER_LITERAL.search(line)
    ]
    assert found == []

"""The house: the schemas and volumes of staging and prod (house.yml) and of dev (SQL)."""

import json
import re

import pytest
import yaml

from lakehouse.generate import write_all

PLATFORM = "domain: acme\nproject: demo_project\n"


def make_job(root, name, kind, description):
    folder = root / "jobs" / name
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(f"description: {description}\nkind: {kind}\n")
    (folder / "01_load.ipynb").write_text(json.dumps({"cells": []}))


@pytest.fixture
def resources(tmp_path):
    (tmp_path / "platform.yml").write_text(PLATFORM)
    make_job(tmp_path, "feed", "source", "Weekly feed prices")
    make_job(tmp_path, "dims", "conformed", "Conformed dimensions")
    make_job(tmp_path, "risk", "mart", "Stockout risk mart")
    write_all(tmp_path, tmp_path)
    return tmp_path / "resources"


def _house(resources):
    return yaml.safe_load((resources / "house.yml").read_text())


def test_house_schemas_by_kind(resources):
    house = _house(resources)
    for target in ("staging", "prod"):
        found = house["targets"][target]["resources"]
        schemas = {(s["catalog_name"], s["name"]) for s in found["schemas"].values()}
        assert schemas == {
            (f"{target}_bronze", "feed"),
            (f"{target}_silver", "acme"),
            (f"{target}_gold", "acme"),
            (f"{target}_gold", "risk"),
            (f"{target}_ops", "acme"),
        }
        schema_of = {
            f"${{resources.schemas.{k}.name}}": s["name"] for k, s in found["schemas"].items()
        }
        volumes = {
            (v["catalog_name"], schema_of[v["schema_name"]], v["name"])
            for v in found["volumes"].values()
        }
        assert volumes == {
            (f"{target}_bronze", "feed", "landing"),
            (f"{target}_ops", "acme", "checkpoints"),
        }
        comments = {s["name"]: s["comment"] for s in found["schemas"].values()}
        assert comments["feed"] == "Weekly feed prices"
        assert comments["risk"] == "Stockout risk mart"
        for item in [*found["schemas"].values(), *found["volumes"].values()]:
            assert item["lifecycle"] == {"prevent_destroy": True}


def test_house_has_no_grants_and_no_dev(resources):
    house = _house(resources)
    assert set(house) == {"targets"}
    assert set(house["targets"]) == {"staging", "prod"}
    body = yaml.safe_dump(house)
    assert "grants" not in body and "dev_" not in body


def test_dev_house_sql_is_idempotent(resources):
    sql = (resources / "dev_house.sql").read_text()
    code = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    statements = [s.strip() for s in code.split(";") if s.strip()]
    assert len(statements) == 7  # five schemas, two volumes
    for statement in statements:
        assert re.match(
            r"CREATE (SCHEMA|VOLUME) IF NOT EXISTS dev_(bronze|silver|gold|ops)\.", statement
        )
        assert "COMMENT '" in statement
    assert "CREATE VOLUME IF NOT EXISTS dev_bronze.feed.landing" in sql
    assert "CREATE VOLUME IF NOT EXISTS dev_ops.acme.checkpoints" in sql
    assert not re.search(r"\b(staging|prod)_", sql)


def test_a_mart_named_after_the_domain_is_refused(tmp_path):
    (tmp_path / "platform.yml").write_text(PLATFORM)
    make_job(tmp_path, "acme", "mart", "Clash")
    with pytest.raises(ValueError, match="acme"):
        write_all(tmp_path, tmp_path)


def test_house_files_survive_regeneration(resources):
    root = resources.parent
    first = {p: p.read_text() for p in write_all(root, root)}
    assert (resources / "house.yml").read_text() == first[resources / "house.yml"]
    assert (resources / "dev_house.sql").is_file()

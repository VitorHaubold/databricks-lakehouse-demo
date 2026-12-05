"""platform.yml: the domain, the project, the platform pin, the app's marts, warehouse access."""

import json

import pytest

from lakehouse.generate import read_settings, write_all

IDS = "domain: acme\nproject: demo_project\n"


def _platform(tmp_path, text):
    (tmp_path / "platform.yml").write_text(text)
    return tmp_path


def test_read_settings_reads_every_key(tmp_path):
    text = IDS + (
        "version: 3.0.0\napp:\n  marts: [risk]\n"
        "warehouse_groups:\n  analysts: CAN_USE\n  engineers: CAN_USE\n"
    )
    settings = read_settings(_platform(tmp_path, text))
    assert (settings.domain, settings.project, settings.version) == (
        "acme",
        "demo_project",
        "3.0.0",
    )
    assert settings.app_marts == ["risk"]
    assert settings.warehouse_groups == {"analysts": "CAN_USE", "engineers": "CAN_USE"}


def test_optional_keys_default_to_nothing(tmp_path):
    settings = read_settings(_platform(tmp_path, IDS))
    assert (settings.version, settings.app_marts, settings.warehouse_groups) == (None, None, {})


@pytest.mark.parametrize(
    ("extra", "key"),
    [
        ("version: latest\n", "version"),
        ("app: [risk]\n", "app"),
        ("app:\n  marts: risk\n", "app"),
        ("warehouse_groups:\n  admins: CAN_USE\n", "warehouse_groups"),
        ("warehouse_groups:\n  analysts: CAN_READ\n", "warehouse_groups"),
        ("marts: [risk]\n", "marts"),
    ],
)
def test_a_bad_key_is_named(tmp_path, extra, key):
    with pytest.raises(ValueError, match=key):
        read_settings(_platform(tmp_path, IDS + extra))


def test_a_missing_file_is_named(tmp_path):
    with pytest.raises(ValueError, match=r"platform\.yml"):
        read_settings(tmp_path)


def test_app_marts_must_be_mart_jobs(tmp_path):
    folder = tmp_path / "jobs" / "feed"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text("description: Feed\nkind: source\n")
    (folder / "01_load.ipynb").write_text(json.dumps({"cells": []}))
    for marts in ("[feed]", "[nope]"):
        _platform(tmp_path, IDS + f"app:\n  marts: {marts}\n")
        with pytest.raises(ValueError, match=r"app\.marts"):
            write_all(tmp_path, tmp_path)

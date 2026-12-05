"""`platform.yml` at the root of a jobs repo: what the generator and the Terraform stacks read."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

PLATFORM_FILE = "platform.yml"
IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*")
KEYS = ("version", "domain", "project", "app", "warehouse_groups")
GROUPS = ("engineers", "analysts", "viewers")
WAREHOUSE_LEVELS = ("CAN_USE", "CAN_MONITOR", "CAN_MANAGE")


@dataclass(frozen=True)
class PlatformSettings:
    """`version` None builds the wheel locally; `app_marts` None: the domain has no app."""

    version: str | None
    domain: str
    project: str
    app_marts: list[str] | None
    warehouse_groups: dict[str, str]


def _bad(key: str, rule: str) -> ValueError:
    return ValueError(f"{PLATFORM_FILE}: `{key}` {rule}")


def _name(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise _bad(key, "is missing" if value is None else "must be a lowercase identifier")
    return value


def _version(data: dict) -> str | None:
    version = None if "version" not in data else str(data["version"])
    if version is not None and not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise _bad("version", "must be <major>.<minor>.<patch>")
    return version


def _app_marts(data: dict) -> list[str] | None:
    if "app" not in data:
        return None
    marts = data["app"].get("marts") if isinstance(data["app"], dict) else None
    if not isinstance(marts, list) or not all(isinstance(m, str) for m in marts):
        raise _bad("app", "must be a mapping with `marts`, a list of mart job names")
    return marts


def _warehouse_groups(data: dict) -> dict[str, str]:
    groups = data.get("warehouse_groups", {})
    if not isinstance(groups, dict) or not all(
        group in GROUPS and level in WAREHOUSE_LEVELS for group, level in groups.items()
    ):
        rule = f"maps {', '.join(GROUPS)} to one of {', '.join(WAREHOUSE_LEVELS)}"
        raise _bad("warehouse_groups", rule)
    return dict(groups)


def read_settings(jobs_root: Path) -> PlatformSettings:
    """The `platform.yml` of `jobs_root`. `ValueError` names the file when it is missing, or the
    key that is missing, unknown or wrong."""
    path = jobs_root / PLATFORM_FILE
    if not path.is_file():
        raise ValueError(f"{PLATFORM_FILE}: not found in {jobs_root}")
    data = yaml.safe_load(path.read_text())
    data = data if isinstance(data, dict) else {}
    if unknown := sorted(str(key) for key in set(data) - set(KEYS)):
        raise _bad(", ".join(unknown), f"is not a key; the keys are {', '.join(KEYS)}")
    return PlatformSettings(
        _version(data),
        _name(data, "domain"),
        _name(data, "project"),
        _app_marts(data),
        _warehouse_groups(data),
    )

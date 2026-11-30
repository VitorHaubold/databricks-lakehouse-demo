"""The sources and marts of the pipeline put together, for tests that run all of it.

Every package under `sources/` and `datamarts/` is found by `lakehouse.tasks`, so a new one is
included with no edit here. Importable in tests through `pythonpath` in pyproject.toml.
"""

from lakehouse.silver import ensure_silver_tables
from lakehouse.tasks import discover_packages
from sources import m5

PACKAGES = discover_packages()


def _merged(attribute: str) -> dict:
    return {
        key: value for package in PACKAGES for key, value in getattr(package, attribute, {}).items()
    }


SOURCES = _merged("SOURCES")
M5_SOURCES = tuple(m5.SOURCES)
KEYS = _merged("KEYS")
RULES = _merged("RULES")
SILVER_TABLES = _merged("TABLES")


def gold_schema(table: str) -> str:
    """The schema of a gold table: the dimensions are conformed, every fact is the mart's."""
    return "conformed" if table.startswith("dim_") else "stockout_risk"


def ensure_all_silver_tables(spark, names) -> None:
    ensure_silver_tables(spark, names, SILVER_TABLES)

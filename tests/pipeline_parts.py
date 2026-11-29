"""The sources and marts of the pipeline put together, for tests that run all of it.

Importable in tests through `pythonpath` in pyproject.toml.
"""

from datamarts import stockout_risk
from lakehouse.silver import ensure_silver_tables
from sources import m5, open_meteo

SOURCES = {**m5.SOURCES, **open_meteo.SOURCES}
M5_SOURCES = tuple(m5.SOURCES)
KEYS = {**m5.KEYS, **open_meteo.KEYS}
RULES = {**m5.RULES, **open_meteo.RULES}
SILVER_TABLES = {**m5.TABLES, **open_meteo.TABLES, **stockout_risk.TABLES}


def gold_schema(table: str) -> str:
    """The schema of a gold table: the dimensions are conformed, every fact is the mart's."""
    return "conformed" if table.startswith("dim_") else "stockout_risk"


def ensure_all_silver_tables(spark, names) -> None:
    ensure_silver_tables(spark, names, SILVER_TABLES)

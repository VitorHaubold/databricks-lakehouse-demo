"""The sources and marts of the pipeline put together, for tests that run all of it.

Every package under `sources/` and `datamarts/` is found by `lakehouse.tasks`, so a new one is
included with no edit here. Importable in tests through `pythonpath` in pyproject.toml.
"""

import shutil

from notebooks import run_notebook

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


def run_weather(spark, names, step: str, volumes, run_id: str = "run-1", code_cells=None):
    """Run a step of the `open_meteo` job (`01_ingest`, `02_bronze`, `03_silver`) on local Spark.

    `volumes` is the local folder standing in for `/Volumes`; `code_cells` runs only the first N
    code cells of the notebook.
    """
    return run_notebook(
        spark,
        f"jobs/open_meteo/{step}.ipynb",
        volumes_root=volumes,
        code_cells=code_cells,
        catalog=names.catalog,
        env="dev",
        run_id=run_id,
    )


def land_weather(synthetic_root, volumes, names) -> None:
    """Copy the synthetic weather files into the landing volume of the `open_meteo` job."""
    shutil.copytree(
        synthetic_root / "open_meteo", volumes / names.catalog / "landing" / "open_meteo",
        dirs_exist_ok=True,
    )  # fmt: skip


def ensure_all_silver_tables(spark, names) -> None:
    """The silver tables of the old-style sources, and `silver.weather_daily` of the job (its
    CREATE is the first two code cells of `03_silver`)."""
    ensure_silver_tables(spark, names, SILVER_TABLES)
    run_weather(spark, names, "03_silver", None, code_cells=2)

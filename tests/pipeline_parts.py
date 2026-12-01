"""The marts and jobs of the pipeline put together, for tests that run all of it.

Every package under `datamarts/` is found by `lakehouse.tasks`, so a new one is included with no
edit here. Importable in tests through `pythonpath` in pyproject.toml.
"""

import shutil

from notebooks import run_notebook

from lakehouse.silver import ensure_silver_tables
from lakehouse.tasks import discover_packages

PACKAGES = discover_packages()


def _merged(attribute: str) -> dict:
    return {
        key: value for package in PACKAGES for key, value in getattr(package, attribute, {}).items()
    }


SILVER_TABLES = _merged("TABLES")
M5_BRONZE = ("m5_sales_wide", "m5_sales_feed", "m5_calendar", "m5_sell_prices")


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


def run_m5(spark, names, step: str, volumes, run_id: str = "run-1", **options):
    """Run a step of the `m5` job (`01_ingest` ... `05_reconcile`) on local Spark.

    `volumes` is the local folder standing in for `/Volumes`. `options` are `code_cells` (run only
    the first N code cells) and `secrets` (what `dbutils.secrets.get` returns, by key).
    """
    return run_notebook(
        spark,
        f"jobs/m5/{step}.ipynb",
        volumes_root=volumes,
        catalog=names.catalog,
        env="dev",
        run_id=run_id,
        **options,
    )


def land_m5(synthetic_root, volumes, names, weeks=(1, 2, 3, 4)) -> None:
    """Copy the synthetic M5 files into the landing volume of the `m5` job.

    The backfill, calendar and prices are always copied; of the weekly feed only the given weeks,
    as if `make replay` had released them into `sales_feed`.
    """
    landing = volumes / names.catalog / "landing" / "m5"
    shutil.copytree(
        synthetic_root / "m5",
        landing,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("sales_feed"),
    )
    for week in weeks:
        shutil.copytree(
            synthetic_root / "m5" / "sales_feed" / f"week={week}",
            landing / "sales_feed" / f"week={week}",
            dirs_exist_ok=True,
        )


def land_weather(synthetic_root, volumes, names) -> None:
    """Copy the synthetic weather files into the landing volume of the `open_meteo` job."""
    shutil.copytree(
        synthetic_root / "open_meteo", volumes / names.catalog / "landing" / "open_meteo",
        dirs_exist_ok=True,
    )  # fmt: skip


def ensure_all_silver_tables(spark, names) -> None:
    """The tables of the marts, and those the jobs create: their CREATE is in the first two code
    cells of the notebook (`silver.weather_daily`, the m5 tables)."""
    ensure_silver_tables(spark, names, SILVER_TABLES)
    run_weather(spark, names, "03_silver", None, code_cells=2)
    for step in ("02_bronze", "03_silver_reference", "04_silver_sales"):
        run_m5(spark, names, step, None, code_cells=2)

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession

from stockout_radar.config import LAYERS, Names

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    warehouse = tmp_path_factory.mktemp("warehouse")
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("stockout-radar-tests")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        )
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.databricks.delta.snapshotPartitions", "2")
        .config("spark.sql.warehouse.dir", str(warehouse))
    )
    session = configure_spark_with_delta_pip(builder).getOrCreate()
    names = Names("spark_catalog")
    for layer in LAYERS:
        session.sql(f"CREATE DATABASE IF NOT EXISTS {names.schema(layer).split('.')[1]}")
    yield session
    session.stop()


def _synthetic(out: Path, *args: str) -> Path:
    """Synthetic landing files arranged as `<root>/m5/<subdir>` and `<root>/open_meteo/daily`."""
    script = REPO / "scripts" / "generate_synthetic.py"
    subprocess.run([sys.executable, str(script), "--out-dir", str(out), *args], check=True)
    m5 = out / "m5"
    m5.mkdir()
    for folder in ("sales_wide", "calendar", "sell_prices"):
        shutil.move(out / "landing" / folder, m5 / folder)
    shutil.move(out / "feed", m5 / "sales_feed")
    return out


@pytest.fixture(scope="session")
def synthetic_root(tmp_path_factory) -> Path:
    return _synthetic(tmp_path_factory.mktemp("synthetic"))


@pytest.fixture(scope="session")
def synthetic_with_bad_rows(tmp_path_factory):
    """Factory: the synthetic files with `count` invalid rows added to feed week 1."""

    def make(count: int) -> Path:
        return _synthetic(
            tmp_path_factory.mktemp(f"synthetic_bad_{count}"), "--bad-rows", str(count)
        )

    return make


@pytest.fixture(scope="session")
def synthetic_bad_root(synthetic_with_bad_rows) -> Path:
    """The same files with 5 invalid rows added to feed week 1."""
    return synthetic_with_bad_rows(5)


@pytest.fixture
def names(spark) -> Names:
    return Names("spark_catalog")

from pathlib import Path

import pytest
from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession

from lakehouse.config import Names

FIXTURE_JOBS = Path(__file__).resolve().parents[1] / "fixtures" / "jobs"
# The local session has one catalog, so each namespace the tests use is a schema of it.
SCHEMAS = ("silver", "conformed", "ops", "gold_risk")


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    warehouse = tmp_path_factory.mktemp("warehouse")
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("lakehouse-tests")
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
    for schema in SCHEMAS:
        session.sql(f"CREATE DATABASE IF NOT EXISTS {schema}")
    yield session
    session.stop()


@pytest.fixture
def names(spark) -> Names:
    """The ops namespace of the local session: `spark_catalog.ops`."""
    return Names("spark_catalog.ops")


@pytest.fixture
def resolve():
    """Table id to full name in the local session: `silver.t` is `spark_catalog.silver.t`,
    `gold.<job>.t` is `spark_catalog.gold_<job>.t`."""

    def local(table_id: str) -> str:
        *schema, table = table_id.split(".")
        return f"spark_catalog.{'_'.join(schema)}.{table}"

    return local


@pytest.fixture
def jobs_dir() -> Path:
    """Two tiny hand-made job folders: the source `items` owns silver.dim_item, the mart `risk`
    reads it."""
    return FIXTURE_JOBS

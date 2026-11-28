import os

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from stockout_radar.bronze.sources import BronzeSource
from stockout_radar.config import Names

LOCATION_PATTERN = "/daily/([^/]+)/"


def _read(
    spark: SparkSession, source: BronzeSource, path: str, checkpoint: str, autoloader: bool
) -> DataFrame:
    if autoloader:
        reader = (
            spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", source.fmt)
            .option("cloudFiles.schemaLocation", f"{checkpoint}/schema")
            .option("cloudFiles.schemaEvolutionMode", "rescue")
        )
        if source.partition_columns:
            columns = ",".join(source.partition_columns)
            reader = reader.option("cloudFiles.partitionColumns", columns)
    else:
        reader = spark.readStream.format(source.fmt)
        if not source.partition_columns:
            # Auto Loader lists subfolders by default; the plain file source needs this option,
            # and it turns off `key=value` folder discovery, so only sources without those.
            reader = reader.option("recursiveFileLookup", "true")
    reader = reader.schema(source.schema)
    if source.fmt == "csv":
        reader = reader.option("header", "true")
    df = reader.load(path)
    if not autoloader:
        df = df.withColumn("_rescued_data", F.lit(None).cast("string"))
    return df


def stream_to_bronze(
    spark: SparkSession,
    source: BronzeSource,
    names: Names,
    *,
    autoloader: bool = True,
    landing_root: str | None = None,
    checkpoint_root: str | None = None,
) -> int:
    """Load the files that are new since the last run into the bronze table; return rows read.

    `landing_root` and `checkpoint_root` replace the Unity Catalog volumes; local tests use them
    together with `autoloader=False`, because Auto Loader exists only on Databricks.
    """
    volume_path = f"{landing_root}/{source.volume}" if landing_root else None
    path = f"{volume_path or names.volume('landing', source.volume)}/{source.subdir}"
    checkpoint = f"{checkpoint_root or names.volume('ops', 'checkpoints')}/{source.table}"
    if not os.path.isdir(path):
        # Nothing has landed yet (e.g. no weekly file before the first `make replay`); Auto Loader
        # fails on a missing path, so report 0 rows. /Volumes paths are local files on Databricks.
        return 0

    df = _read(spark, source, path, checkpoint, autoloader)
    df = df.withColumn("_ingest_ts", F.current_timestamp()).withColumn(
        "_source_file", F.col("_metadata.file_path")
    )
    if source.table == "open_meteo_daily":
        df = df.withColumn(
            "location_id", F.regexp_extract(F.col("_metadata.file_path"), LOCATION_PATTERN, 1)
        )

    table = names.table("bronze", source.table)
    before = _row_count(spark, table)
    query = (
        df.writeStream.format("delta")
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .toTable(table)
    )
    query.awaitTermination()
    # Bronze is append-only, so the rows read are the growth of the table. Stream progress can't
    # be used: on serverless (Spark Connect) numInputRows comes back as None.
    return _row_count(spark, table) - before


def _row_count(spark: SparkSession, table: str) -> int:
    return spark.table(table).count() if spark.catalog.tableExists(table) else 0

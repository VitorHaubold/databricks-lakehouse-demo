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

    df = _read(spark, source, path, checkpoint, autoloader)
    df = df.withColumn("_ingest_ts", F.current_timestamp()).withColumn(
        "_source_file", F.col("_metadata.file_path")
    )
    if source.table == "open_meteo_daily":
        df = df.withColumn(
            "location_id", F.regexp_extract(F.col("_metadata.file_path"), LOCATION_PATTERN, 1)
        )

    query = (
        df.writeStream.format("delta")
        .option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)
        .toTable(names.table("bronze", source.table))
    )
    query.awaitTermination()
    return sum(progress["numInputRows"] for progress in query.recentProgress)

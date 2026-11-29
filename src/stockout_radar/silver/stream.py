from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from stockout_radar.config import Names
from stockout_radar.quality import RULES, record, split
from stockout_radar.silver.merge import merge
from stockout_radar.silver.tables import KEYS


@dataclass(frozen=True)
class SilverStream:
    """A bronze table, the silver table it feeds and the batch transform between them.

    `transform` runs on the server on serverless (Spark Connect): it must read any other table
    through `batch.sparkSession`, never through a session captured from the caller.
    """

    bronze_table: str
    target_table: str
    transform: Callable[[DataFrame], DataFrame]

    @property
    def name(self) -> str:
        return f"silver_{self.target_table}_from_{self.bronze_table}"


def _rows_checked(
    spark: SparkSession, names: Names, target: str, run_id: str, since: datetime
) -> int:
    first_rule = RULES[target][0].name
    total = (
        spark.table(names.table("ops", "dq_results"))
        .where(
            (F.col("run_id") == run_id)
            & (F.col("table_name") == target)
            & (F.col("rule_name") == first_rule)
            & (F.col("checked_ts") >= F.lit(since))
        )
        .agg(F.sum("rows_checked"))
        .first()[0]
    )
    return int(total or 0)


def stream_to_silver(
    spark: SparkSession,
    names: Names,
    stream: SilverStream,
    run_id: str,
    *,
    checkpoint_root: str | None = None,
) -> int:
    """Merge the bronze rows that are new since the last run into a silver table.

    Each batch is transformed, split by the quality rules (before the dedupe, so a bad row that
    shares a key with a good one is quarantined), merged, and its quarantine and rule results are
    recorded. Returns the transformed rows checked by this call. On serverless (Spark Connect) the
    batch function runs on the server, so the count is read back from `ops.dq_results`.
    `checkpoint_root` replaces the checkpoints volume (local tests).
    """
    source = names.table("bronze", stream.bronze_table)
    if not spark.catalog.tableExists(source):
        # Bronze creates its tables even before anything lands; this guards partial re-runs
        # (`--only`) of silver tasks before bronze ever ran: nothing to merge.
        return 0
    root = checkpoint_root or names.volume("ops", "checkpoints")
    table_name = stream.target_table
    target = names.table("silver", table_name)
    keys = KEYS[table_name]
    transform = stream.transform

    def merge_batch(batch: DataFrame, _batch_id: int) -> None:
        session = batch.sparkSession
        valid, quarantined, results = split(transform(batch), table_name, run_id)
        merge(session, target, valid, keys)
        record(session, names, quarantined, results, run_id)

    started = spark.sql("SELECT current_timestamp()").first()[0]
    query = (
        spark.readStream.table(source)
        .writeStream.option("checkpointLocation", f"{root}/{stream.name}")
        .trigger(availableNow=True)
        .foreachBatch(merge_batch)
        .start()
    )
    query.awaitTermination()
    return _rows_checked(spark, names, table_name, run_id, started)

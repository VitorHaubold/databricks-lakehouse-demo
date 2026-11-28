from functools import reduce

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

UPDATED = "_updated_ts"


def _latest_per_key(updates: DataFrame, keys: list[str]) -> DataFrame:
    """Keep the row with the max `_ingest_ts` per key; ties are copies of the same row."""
    order = Window.partitionBy(*keys).orderBy(F.col("_ingest_ts").desc())
    return (
        updates.withColumn("_rank", F.row_number().over(order))
        .where(F.col("_rank") == 1)
        .drop("_rank")
    )


def _any_differs(columns: list[str]) -> str:
    return " OR ".join(f"NOT (t.{c} <=> s.{c})" for c in columns)


def merge(spark: SparkSession, target: str, updates: DataFrame, keys: list[str]) -> None:
    """Upsert `updates` into the Delta table `target`, one row per key, latest `_ingest_ts` wins.

    Columns not in the target (`_ingest_ts`, `_source_file`, `_is_known_*`, ...) are dropped.
    Rows identical to the target's are removed first and the MERGE is skipped when none remain:
    a Delta MERGE that changes nothing still writes a new table version.
    """
    table = spark.table(target)
    columns = [c for c in table.columns if c != UPDATED]
    latest = _latest_per_key(updates, keys).select(*columns)
    same: list[Column] = [F.col(f"s.{c}").eqNullSafe(F.col(f"t.{c}")) for c in columns]
    changed = latest.alias("s").join(table.alias("t"), reduce(Column.__and__, same), "left_anti")
    if changed.isEmpty():
        return

    view = f"_silver_merge_{target.rsplit('.', 1)[-1]}"
    changed.createOrReplaceTempView(view)
    values = [c for c in columns if c not in keys]
    update = ", ".join([f"t.{c} = s.{c}" for c in values] + [f"t.{UPDATED} = current_timestamp()"])
    insert_values = ", ".join([f"s.{c}" for c in columns] + ["current_timestamp()"])
    spark.sql(
        f"""
        MERGE INTO {target} AS t
        USING {view} AS s
        ON {" AND ".join(f"t.{k} = s.{k}" for k in keys)}
        WHEN MATCHED AND ({_any_differs(values)}) THEN UPDATE SET {update}
        WHEN NOT MATCHED THEN INSERT ({", ".join([*columns, UPDATED])}) VALUES ({insert_values})
        """
    )
    spark.catalog.dropTempView(view)

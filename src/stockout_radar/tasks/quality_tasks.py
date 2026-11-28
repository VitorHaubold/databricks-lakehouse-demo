from pyspark.sql import functions as F

from stockout_radar.quality import (
    ensure_ops_tables,
    reconcile_backfill,
    record_reconciliation,
)
from stockout_radar.silver import ensure_silver_tables
from stockout_radar.tasks.context import TaskContext
from stockout_radar.tasks.runs import tracked


def _reconcile(ctx: TaskContext) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_silver_tables(spark, names)
    ensure_ops_tables(spark, names)
    quarantined = (
        spark.table(names.table("ops", "quarantine"))
        .where(
            (F.col("source_table") == "sales_daily")
            & (F.get_json_object("record_json", "$.record_source") == "legacy_backfill")
        )
        .count()
    )
    results = reconcile_backfill(
        spark.table(names.table("bronze", "m5_sales_wide")),
        spark.table(names.table("silver", "sales_daily")),
        quarantined,
    )
    record_reconciliation(spark, names, results, ctx.run_id)
    mismatched = [
        f"{r.check_name} (legacy {r.legacy_value}, lakehouse {r.lakehouse_value})"
        for r in results
        if not r.matches
    ]
    if mismatched:
        raise RuntimeError("Backfill reconciliation failed: " + "; ".join(mismatched))
    return len(results)


def reconcile(ctx: TaskContext) -> int:
    """Compare the legacy backfill with silver, record the checks and fail on a mismatch."""
    return tracked(ctx, "reconcile", lambda: _reconcile(ctx))

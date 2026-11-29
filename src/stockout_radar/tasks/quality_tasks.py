from datetime import date, datetime

from pyspark.sql import functions as F

from stockout_radar.quality import (
    RuleResult,
    ensure_ops_tables,
    evaluate_run,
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


def _latest_risk(ctx: TaskContext) -> tuple[date | None, int]:
    """The as-of day of the newest gold risk snapshot and its row count; (None, 0) when none."""
    table = ctx.names.table("gold", "fact_stockout_risk")
    if not ctx.spark.catalog.tableExists(table):
        return None, 0
    latest = (
        ctx.spark.table(table)
        .groupBy("as_of_date_key")
        .count()
        .orderBy(F.col("as_of_date_key").desc())
        .first()
    )
    if latest is None:
        return None, 0
    return datetime.strptime(str(latest["as_of_date_key"]), "%Y%m%d").date(), latest["count"]


def _dq_checks(ctx: TaskContext) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_ops_tables(spark, names)
    results = [
        RuleResult(r["table_name"], r["rule_name"], r["rows_checked"], r["rows_failed"])
        for r in spark.table(names.table("ops", "dq_results"))
        .where(F.col("run_id") == ctx.run_id)
        .collect()
    ]
    sales = spark.table(names.table("silver", "sales_daily"))
    latest_sales_date = ctx.as_of_date or sales.agg(F.max("sales_date")).first()[0]
    if latest_sales_date is None:
        raise RuntimeError("Data quality checks failed: silver sales_daily has no rows")
    series_count = sales.select("store_id", "item_id").distinct().count()
    latest_risk_as_of, risk_rows_latest = _latest_risk(ctx)
    messages = evaluate_run(
        results, latest_sales_date, latest_risk_as_of, risk_rows_latest, series_count
    )
    if messages:
        raise RuntimeError("Data quality checks failed: " + "; ".join(messages))
    return len(results)


def dq_checks(ctx: TaskContext) -> int:
    """Fail the run on a failed rule of this run, stale gold or a wrong gold row count."""
    return tracked(ctx, "dq_checks", lambda: _dq_checks(ctx))

from datetime import date, datetime

from pyspark.sql import functions as F

from lakehouse.quality import Declared, RuleResult, check_schemas, ensure_ops_tables, evaluate_run
from lakehouse.runtime import TaskContext, tracked


def _latest_risk(ctx: TaskContext) -> tuple[date | None, int]:
    """The as-of day of the newest gold risk snapshot and its row count; (None, 0) when none."""
    table = ctx.names.table("stockout_risk", "fact_stockout_risk")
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


def _dq_checks(ctx: TaskContext, declared: Declared, contract: Declared) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_ops_tables(spark, names)
    drift = check_schemas(spark, names, declared, contract)
    sales_table = names.table("silver", "sales_daily")
    if drift and not spark.catalog.tableExists(sales_table):
        raise RuntimeError("Data quality checks failed: " + "; ".join(drift))
    results = [
        RuleResult(r["table_name"], r["rule_name"], r["rows_checked"], r["rows_failed"])
        for r in spark.table(names.table("ops", "dq_results"))
        .where(F.col("run_id") == ctx.run_id)
        .collect()
    ]
    sales = spark.table(sales_table)
    latest_sales_date = ctx.as_of_date or sales.agg(F.max("sales_date")).first()[0]
    if latest_sales_date is None:
        raise RuntimeError("Data quality checks failed: silver sales_daily has no rows")
    series_count = sales.select("store_id", "item_id").distinct().count()
    latest_risk_as_of, risk_rows_latest = _latest_risk(ctx)
    messages = evaluate_run(
        results, latest_sales_date, latest_risk_as_of, risk_rows_latest, series_count
    )
    messages += drift
    if messages:
        raise RuntimeError("Data quality checks failed: " + "; ".join(messages))
    return len(results)


def dq_checks(
    ctx: TaskContext, declared: Declared | None = None, contract: Declared | None = None
) -> int:
    """Fail the run on a failed rule of this run, stale gold, a wrong gold row count, a table
    whose columns differ from `declared`, or a table or view that breaks the consumer `contract`.

    `lakehouse.tasks` passes what every source and mart declares; without them only the rule and
    gold checks run.
    """
    return tracked(ctx, "dq_checks", lambda: _dq_checks(ctx, declared or {}, contract or {}))

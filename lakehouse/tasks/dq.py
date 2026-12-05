from collections.abc import Callable

from pyspark.sql import functions as F

from lakehouse.quality import Declared, RuleResult, check_schemas, ensure_ops_tables
from lakehouse.runtime import TaskContext, tracked


def _dq_checks(
    ctx: TaskContext, declared: Declared, contract: Declared, resolve: Callable[[str], str]
) -> int:
    spark, names = ctx.spark, ctx.names
    ensure_ops_tables(spark, names)
    results = [
        RuleResult(r["table_name"], r["rule_name"], r["rows_checked"], r["rows_failed"])
        for r in spark.table(names.table("dq_results"))
        .where(F.col("run_id") == ctx.run_id)
        .collect()
    ]
    messages = [
        f"rule failed: {r.table_name}.{r.rule_name} ({r.rows_failed} rows)"
        for r in results
        if not r.passed
    ]
    messages += check_schemas(spark, resolve, declared, contract)
    if messages:
        raise RuntimeError("Data quality checks failed: " + "; ".join(messages))
    return len(results)


def dq_checks(
    ctx: TaskContext, declared: Declared, contract: Declared, resolve: Callable[[str], str]
) -> int:
    """Fail the run on a failed rule of this run, a table whose columns differ from `declared`,
    or a table or view that breaks the consumer `contract`.

    `declared` and `contract` come from `lakehouse.tasks.discovery`; `resolve` turns a table id
    into its full name (`lakehouse.config.resolve` with the environment and domain). The checks
    of one job's own gold tables are a step of that job. Returns the number of rule results of
    this run.
    """
    return tracked(ctx, "dq_checks", lambda: _dq_checks(ctx, declared, contract, resolve))

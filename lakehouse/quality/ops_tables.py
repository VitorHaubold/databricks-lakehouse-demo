from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from lakehouse.config import Names
from lakehouse.quality.ddl import Declared, parse_create_tables
from lakehouse.quality.reconcile import ReconResult
from lakehouse.quality.rules import RuleResult

CREATE_QUARANTINE = """
CREATE TABLE IF NOT EXISTS {table} (
    run_id STRING COMMENT 'Job run id of the run that quarantined the row',
    source_table STRING COMMENT 'Silver table the row was meant for',
    rule_name STRING COMMENT 'First rule the row failed',
    record_json STRING COMMENT 'The rejected row as JSON, with the values as they arrived',
    quarantined_ts TIMESTAMP COMMENT 'When the row was quarantined'
) USING DELTA
COMMENT 'Rows rejected by a data quality rule, kept so nothing is lost silently'
"""
CREATE_DQ_RESULTS = """
CREATE TABLE IF NOT EXISTS {table} (
    run_id STRING COMMENT 'Job run id',
    table_name STRING COMMENT 'Silver table the rule was checked on',
    rule_name STRING COMMENT 'Rule name from the rules declared in the quality module',
    rows_checked BIGINT COMMENT 'Rows the rule was evaluated on',
    rows_failed BIGINT COMMENT 'Rows that failed the rule, including rows another rule also failed',
    passed BOOLEAN COMMENT 'TRUE when no row failed',
    checked_ts TIMESTAMP COMMENT 'When the rule was checked'
) USING DELTA
COMMENT 'One row per rule per table per batch: how many rows were checked and how many failed'
"""
CREATE_RECONCILIATION = """
CREATE TABLE IF NOT EXISTS {table} (
    run_id STRING COMMENT 'Job run id',
    check_name STRING COMMENT 'Reconciliation check, for example rows_x_day_columns',
    legacy_value BIGINT COMMENT 'Value computed from the legacy backfill (bronze)',
    lakehouse_value BIGINT COMMENT 'Value computed from the lakehouse (silver and quarantine)',
    matches BOOLEAN COMMENT 'TRUE when both values are equal',
    checked_ts TIMESTAMP COMMENT 'When the check ran'
) USING DELTA
COMMENT 'Legacy versus lakehouse totals for the backfill; a mismatch fails the run'
"""
CREATE_CONTEXT_NODES = """
CREATE TABLE IF NOT EXISTS {table} (
    id STRING COMMENT 'Node id: kind and name, for example job:fuel_prices or table:silver.items',
    kind STRING COMMENT 'job, step, table, volume or rule',
    name STRING COMMENT 'Job, task or rule name, or schema.table',
    attrs MAP<STRING, STRING> COMMENT 'Facts about the node: owner, columns as JSON, description'
) USING DELTA
COMMENT 'The job graph built from the job folders by the context_graph task; rewritten each run'
"""
CREATE_CONTEXT_EDGES = """
CREATE TABLE IF NOT EXISTS {table} (
    src STRING COMMENT 'Id of the node the edge starts at',
    dst STRING COMMENT 'Id of the node the edge ends at',
    kind STRING COMMENT 'OWNS, RUNS_AFTER, HAS_STEP, READS, WRITES or APPLIES_TO'
) USING DELTA
COMMENT 'How the nodes of ops.context_nodes connect; rewritten each run'
"""
CREATE_CONTEXT_RULES = """
CREATE TABLE IF NOT EXISTS {table} (
    id STRING COMMENT 'Rule id from the validator, for example notebook.linear, or min_version',
    topic STRING COMMENT 'Rule topic, or platform for the min_version row',
    text STRING COMMENT 'What the rule says; for min_version, the oldest platform version to use',
    fix STRING COMMENT 'How to fix a violation of the rule'
) USING DELTA
COMMENT 'The job rules and the minimum platform version; rewritten each run'
"""
CREATE_CONTEXT_CALLS = """
CREATE TABLE IF NOT EXISTS {table} (
    called_ts TIMESTAMP COMMENT 'When the tool call finished',
    user_email STRING COMMENT 'Caller email (App proxy header x-forwarded-email), or empty',
    tool STRING COMMENT 'Tool name, for example validate or lineage; never its arguments',
    rule_ids STRING COMMENT 'For validate: failed rule ids, comma-separated; otherwise empty',
    ok BOOLEAN COMMENT 'FALSE when the tool call ended in an error'
) USING DELTA
COMMENT 'One row per tool call served by the context App (HTTP mode); no arguments, no answers'
"""
DQ_COLUMNS = (
    "run_id STRING, table_name STRING, rule_name STRING, rows_checked BIGINT, "
    "rows_failed BIGINT, passed BOOLEAN"
)
RECON_COLUMNS = (
    "run_id STRING, check_name STRING, legacy_value BIGINT, lakehouse_value BIGINT, matches BOOLEAN"
)


OPS_TABLES = (
    ("quarantine", CREATE_QUARANTINE),
    ("dq_results", CREATE_DQ_RESULTS),
    ("reconciliation", CREATE_RECONCILIATION),
    ("context_nodes", CREATE_CONTEXT_NODES),
    ("context_edges", CREATE_CONTEXT_EDGES),
    ("context_rules", CREATE_CONTEXT_RULES),
    ("context_calls", CREATE_CONTEXT_CALLS),
)


def ensure_ops_tables(spark: SparkSession, names: Names) -> None:
    """Create the ops tables of the quality module and the context server when missing."""
    for table, ddl in OPS_TABLES:
        spark.sql(ddl.format(table=names.table("ops", table)))


def ops_declared() -> Declared:
    """The columns of the tables `ensure_ops_tables` creates, keyed `ops.<table>`."""
    declared: Declared = {}
    for table, ddl in OPS_TABLES:
        declared.update(parse_create_tables(ddl.format(table=f"ops.{table}")))
    return declared


def _append(df: DataFrame, table: str) -> None:
    df.write.format("delta").mode("append").saveAsTable(table)


def _append_checked(spark: SparkSession, rows: list[tuple], columns: str, table: str) -> None:
    """Append `rows` stamped with the Spark clock, so callers can filter on it with SQL."""
    df = spark.createDataFrame(rows, columns).withColumn("checked_ts", F.current_timestamp())
    _append(df, table)


def record(
    spark: SparkSession,
    names: Names,
    quarantined: DataFrame,
    results: list[RuleResult],
    run_id: str,
) -> None:
    """Append the quarantined rows to `ops.quarantine` and the rule results to `ops.dq_results`."""
    _append(quarantined, names.table("ops", "quarantine"))
    rows = [
        (run_id, r.table_name, r.rule_name, r.rows_checked, r.rows_failed, r.passed)
        for r in results
    ]
    _append_checked(spark, rows, DQ_COLUMNS, names.table("ops", "dq_results"))


def record_reconciliation(
    spark: SparkSession, names: Names, results: list[ReconResult], run_id: str
) -> None:
    """Append the reconciliation results to `ops.reconciliation`."""
    rows = [(run_id, r.check_name, r.legacy_value, r.lakehouse_value, r.matches) for r in results]
    _append_checked(spark, rows, RECON_COLUMNS, names.table("ops", "reconciliation"))

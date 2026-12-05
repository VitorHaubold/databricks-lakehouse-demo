from pyspark.sql import DataFrame, SparkSession

from lakehouse.config import Names
from lakehouse.quality.ops_tables import ensure_ops_tables, record
from lakehouse.quality.rules import Rule, split


def check(
    spark: SparkSession,
    ops: str,
    table: str,
    df: DataFrame,
    rules: dict[str, str],
    run_id: str,
) -> DataFrame:
    """Check the rows of `df` against quality rules and return only the good ones.

    `ops` is the `ops` namespace of the job (`<catalog>.<schema>`, the job parameter of that name).
    `table` is the table the rows are meant for, as `schema.table` (for example
    `silver.weather_daily`). `rules` maps a rule name to a SQL condition that is true for a good
    row, for example `{"temp_in_range": "temp_max_c BETWEEN -40 AND 55"}`. A row where the
    condition is false or NULL is bad.

    Bad rows are written to `ops.quarantine` (once each, under the first rule they fail) and the
    counts of every rule to `ops.dq_results`, so nothing is lost silently. Write the returned
    DataFrame to your table. Raises `ValueError` when `rules` is empty.
    """
    names = Names(ops)
    rule_list = tuple(Rule(name, expr) for name, expr in rules.items())
    ensure_ops_tables(spark, names)
    valid, quarantined, results = split(df, table.rsplit(".", maxsplit=1)[-1], rule_list, run_id)
    record(spark, names, quarantined, results, run_id)
    return valid

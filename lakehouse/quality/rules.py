from dataclasses import dataclass

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


@dataclass(frozen=True)
class Rule:
    """A Spark SQL boolean that is TRUE for a valid row. NULL counts as a failure."""

    name: str
    expr: str


@dataclass(frozen=True)
class RuleResult:
    table_name: str
    rule_name: str
    rows_checked: int
    rows_failed: int

    @property
    def passed(self) -> bool:
        return self.rows_failed == 0


def _ok(index: int) -> str:
    return f"_quality_ok_{index}"


def _first_failing(rules: tuple[Rule, ...]) -> Column:
    chain = F.when(~F.col(_ok(0)), F.lit(rules[0].name))
    for index, rule in enumerate(rules[1:], start=1):
        chain = chain.when(~F.col(_ok(index)), F.lit(rule.name))
    return chain


def split(
    df: DataFrame, table_name: str, rules: tuple[Rule, ...], run_id: str
) -> tuple[DataFrame, DataFrame, list[RuleResult]]:
    """Split `df` into valid rows, quarantined rows and one result per rule.

    A row is valid when every rule is TRUE (NULL counts as failed). A bad row is quarantined
    once, under the first rule in `rules` order that it fails; the per-rule counts still count it
    for every rule it fails. Raises ValueError when `rules` is empty.
    """
    if not rules:
        raise ValueError(f"No quality rules for table {table_name!r}")
    columns = df.columns
    flagged = df.select(
        *columns,
        *[
            F.coalesce(F.expr(rule.expr), F.lit(False)).alias(_ok(i))
            for i, rule in enumerate(rules)
        ],
    )
    counts = flagged.agg(
        F.count(F.lit(1)).alias("checked"),
        *[
            F.coalesce(F.sum(F.when(~F.col(_ok(i)), 1).otherwise(0)), F.lit(0)).alias(f"failed_{i}")
            for i in range(len(rules))
        ],
    ).first()
    results = [
        RuleResult(table_name, rule.name, counts["checked"], counts[f"failed_{i}"])
        for i, rule in enumerate(rules)
    ]
    all_ok = F.lit(True)
    for index in range(len(rules)):
        all_ok = all_ok & F.col(_ok(index))
    valid = flagged.where(all_ok).select(*columns)
    quarantined = flagged.where(~all_ok).select(
        F.lit(run_id).alias("run_id"),
        F.lit(table_name).alias("source_table"),
        _first_failing(rules).alias("rule_name"),
        F.to_json(F.struct(*[F.col(c) for c in columns])).alias("record_json"),
        F.current_timestamp().alias("quarantined_ts"),
    )
    return valid, quarantined, results

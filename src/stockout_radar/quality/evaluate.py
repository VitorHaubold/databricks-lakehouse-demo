from datetime import date

from stockout_radar.quality.rules import RuleResult


def evaluate_run(
    results: list[RuleResult],
    latest_sales_date: date,
    latest_risk_as_of: date | None,
    risk_rows_latest: int,
    series_count: int,
) -> list[str]:
    """Return one message per problem in the run; an empty list means all is fine."""
    messages = [
        f"rule failed: {r.table_name}.{r.rule_name} ({r.rows_failed} rows)"
        for r in results
        if not r.passed
    ]
    if latest_risk_as_of != latest_sales_date:
        as_of = latest_risk_as_of.isoformat() if latest_risk_as_of else "none"
        messages.append(f"stale gold: risk as-of {as_of}, sales {latest_sales_date.isoformat()}")
    if risk_rows_latest != series_count:
        messages.append(f"row count: {risk_rows_latest} risk rows, {series_count} series")
    return messages

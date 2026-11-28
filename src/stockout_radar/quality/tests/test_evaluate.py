from datetime import date

from stockout_radar.quality import RuleResult, evaluate_run

SALES_DATE = date(2016, 4, 24)


def test_evaluate_run_flags_stale_and_counts():
    results = [
        RuleResult("sales_daily", "keys_not_null", 100, 0),
        RuleResult("sales_daily", "units_sold_non_negative", 100, 3),
    ]
    messages = evaluate_run(results, SALES_DATE, date(2016, 4, 17), 1499, 1500)
    assert messages == [
        "rule failed: sales_daily.units_sold_non_negative (3 rows)",
        "stale gold: risk as-of 2016-04-17, sales 2016-04-24",
        "row count: 1499 risk rows, 1500 series",
    ]


def test_evaluate_run_reports_missing_risk_as_of():
    messages = evaluate_run([], SALES_DATE, None, 0, 0)
    assert messages == ["stale gold: risk as-of none, sales 2016-04-24"]


def test_evaluate_run_clean_returns_nothing():
    results = [RuleResult("sales_daily", "keys_not_null", 100, 0)]
    assert evaluate_run(results, SALES_DATE, SALES_DATE, 1500, 1500) == []

from types import SimpleNamespace

import pytest
from pyspark.sql import SparkSession

from lakehouse.tasks import DECLARED, DECLARED_BY, TASKS, cli, main

SPARK = object()


@pytest.fixture(autouse=True)
def fake_spark(monkeypatch):
    """No JVM in unit tests: the Spark runtime is an external dependency."""
    monkeypatch.setattr(SparkSession, "builder", SimpleNamespace(getOrCreate=lambda: SPARK))


def test_unknown_task_exits_2():
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "no_such_task", "--env", "dev"])
    assert exit_info.value.code == 2


def test_catalog_defaults_from_env(monkeypatch):
    seen = []
    monkeypatch.setitem(TASKS, "recording", lambda ctx: seen.append(ctx) or 0)

    assert main(["--task", "recording", "--env", "staging"]) == 0
    assert main(["--task", "recording", "--env", "dev", "--catalog", "spark_catalog"]) == 0

    assert [ctx.names.catalog for ctx in seen] == ["staging_supply_chain", "spark_catalog"]
    assert seen[0].run_id == "local"
    assert seen[0].as_of_date is None
    assert seen[0].spark is SPARK


def test_task_failure_propagates(monkeypatch):
    def failing(ctx):
        raise RuntimeError("boom")

    recorded = []
    monkeypatch.setitem(TASKS, "failing", failing)
    monkeypatch.setattr(cli, "record_run", lambda *args: recorded.append(args))

    with pytest.raises(RuntimeError, match="boom"):
        main(["--task", "failing", "--env", "dev"])

    assert len(recorded) == 1
    assert recorded[0][1] == "failing"
    assert recorded[0][4] == "failed"


def test_the_conformed_dimensions_keep_their_columns_and_belong_to_their_job():
    assert DECLARED["conformed.dim_item"] == {
        "item_id": "string",
        "dept_id": "string",
        "category_id": "string",
    }
    assert DECLARED["conformed.dim_store"] == {
        "store_id": "string",
        "state_id": "string",
        "state_name": "string",
        "weather_location_id": "string",
    }
    assert DECLARED["conformed.dim_date"] == {
        "date_key": "int",
        "calendar_date": "date",
        "day_name": "string",
        "day_of_week": "int",
        "is_weekend": "boolean",
        "week_of_year": "int",
        "wm_yr_wk": "int",
        "month": "int",
        "year": "int",
        "event_name": "string",
        "event_type": "string",
        "is_snap_ca": "boolean",
        "is_snap_tx": "boolean",
        "is_snap_wi": "boolean",
    }
    for table in ("dim_date", "dim_store", "dim_item"):
        assert DECLARED_BY[f"conformed.{table}"] == "jobs.conformed_dimensions"


def test_every_pipeline_table_is_declared_with_its_columns():
    declared = DECLARED

    assert declared["silver.item_prices_weekly"]["sell_price"] == "decimal(10,2)"
    assert declared["ops.pipeline_runs"]["started_ts"] == "timestamp"
    assert declared["bronze.open_meteo_daily"]["location_id"] == "string"
    for table in (
        "stockout_risk.fact_stockout_risk",  # a SQL file of the mart
        "stockout_risk.fact_stockout_risk_store",  # the mart's notebook
        "silver.sim_inventory_daily",
        "ops.ingest_watermarks",
        "ops.dq_results",
        "conformed.dim_date",
    ):
        assert table in declared

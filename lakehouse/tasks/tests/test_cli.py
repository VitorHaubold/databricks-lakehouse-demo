from pathlib import Path
from types import SimpleNamespace

import pytest
from pyspark.sql import SparkSession

from lakehouse.tasks import build_tasks, cli, discover, main, platform_declared

SPARK = object()
FOUND = discover(Path(__file__).resolve().parents[3] / "jobs", base=platform_declared())
DECLARED, DECLARED_BY = FOUND.declared, FOUND.declared_by

# The columns of every table of the stockout-risk mart, as they were before it became a job.
MART_TABLES = {
    "silver.sim_inventory_daily": {
        "closing_units": "int",
        "data_source": "string",
        "inventory_date": "date",
        "item_id": "string",
        "lost_sales_units": "int",
        "opening_units": "int",
        "received_units": "int",
        "sold_units": "int",
        "store_id": "string",
    },
    "silver.sim_purchase_orders": {
        "actual_arrival_date": "date",
        "data_source": "string",
        "expected_arrival_date": "date",
        "is_delayed": "boolean",
        "item_id": "string",
        "order_date": "date",
        "po_id": "string",
        "qty_ordered": "int",
        "store_id": "string",
    },
    "stockout_risk.fact_demand_forecast": {
        "as_of_date_key": "int",
        "forecast_date_key": "int",
        "forecast_std": "double",
        "forecast_units": "double",
        "item_id": "string",
        "store_id": "string",
    },
    "stockout_risk.fact_inventory_daily": {
        "closing_units": "int",
        "data_source": "string",
        "date_key": "int",
        "item_id": "string",
        "lost_sales_units": "int",
        "received_units": "int",
        "store_id": "string",
    },
    "stockout_risk.fact_sales_daily": {
        "date_key": "int",
        "item_id": "string",
        "revenue": "decimal(18,2)",
        "sell_price": "decimal(10,2)",
        "store_id": "string",
        "units_sold": "int",
    },
    "stockout_risk.fact_stockout_risk": {
        "as_of_date_key": "int",
        "data_source": "string",
        "days_of_cover": "double",
        "est_stockout_date": "date",
        "forecast_std_7d": "double",
        "forecast_units_7d": "double",
        "inbound_units_7d": "int",
        "item_id": "string",
        "on_hand_units": "int",
        "p_stockout": "double",
        "risk_level": "string",
        "store_id": "string",
        "top_reason": "string",
    },
    "stockout_risk.fact_stockout_risk_store": {
        "as_of_date_key": "int",
        "data_source": "string",
        "forecast_units_7d": "double",
        "inbound_units_7d": "bigint",
        "items": "int",
        "on_hand_units": "bigint",
        "risk_level": "string",
        "store_id": "string",
        "top_reason": "string",
    },
    "stockout_risk.fact_weather_daily": {
        "date_key": "int",
        "precipitation_mm": "double",
        "state_id": "string",
        "temp_max_c": "double",
        "temp_min_c": "double",
    },
}


@pytest.fixture(autouse=True)
def fake_spark(monkeypatch):
    """No JVM in unit tests: the Spark runtime is an external dependency."""
    monkeypatch.setattr(SparkSession, "builder", SimpleNamespace(getOrCreate=lambda: SPARK))


@pytest.fixture
def jobs(tmp_path):
    """A `--jobs-dir` argument that is never read: the tests below replace the tasks."""
    return ["--jobs-dir", str(tmp_path)]


def test_unknown_task_exits_2(jobs):
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "no_such_task", "--env", "dev", *jobs])
    assert exit_info.value.code == 2


def test_jobs_dir_is_required():
    with pytest.raises(SystemExit) as exit_info:
        main(["--task", "dq_checks", "--env", "dev"])
    assert exit_info.value.code == 2


def test_the_wheel_tasks_are_dq_checks_and_context_graph(tmp_path):
    assert set(build_tasks(tmp_path)) == {"dq_checks", "context_graph"}


@pytest.mark.parametrize("task", ["dq_checks", "context_graph"])
def test_a_jobs_dir_without_jobs_fails_the_task_and_records_it(monkeypatch, tmp_path, task):
    recorded = []
    monkeypatch.setattr(cli, "record_run", lambda *args: recorded.append(args))

    with pytest.raises(ValueError, match="no job folders under"):
        main(["--task", task, "--env", "dev", "--jobs-dir", str(tmp_path)])

    assert [(r[1], r[4]) for r in recorded] == [(task, "failed")]


def test_catalog_defaults_from_env(monkeypatch, jobs):
    seen = []
    monkeypatch.setattr(
        cli, "build_tasks", lambda jobs_dir: {"recording": lambda ctx: seen.append(ctx) or 0}
    )

    assert main(["--task", "recording", "--env", "staging", *jobs]) == 0
    assert main(["--task", "recording", "--env", "dev", "--catalog", "spark_catalog", *jobs]) == 0

    assert [ctx.names.catalog for ctx in seen] == ["staging_supply_chain", "spark_catalog"]
    assert seen[0].run_id == "local"
    assert seen[0].spark is SPARK


def test_task_failure_propagates(monkeypatch, jobs):
    def failing(ctx):
        raise RuntimeError("boom")

    recorded = []
    monkeypatch.setattr(cli, "build_tasks", lambda jobs_dir: {"failing": failing})
    monkeypatch.setattr(cli, "record_run", lambda *args: recorded.append(args))

    with pytest.raises(RuntimeError, match="boom"):
        main(["--task", "failing", "--env", "dev", *jobs])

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


def test_the_stockout_risk_tables_keep_their_columns_and_belong_to_their_job():
    for table, columns in MART_TABLES.items():
        assert DECLARED[table] == columns, table
        assert DECLARED_BY[table] == "jobs.stockout_risk", table


def test_every_pipeline_table_is_declared_with_its_columns():
    declared = DECLARED

    assert declared["silver.item_prices_weekly"]["sell_price"] == "decimal(10,2)"
    assert declared["ops.pipeline_runs"]["started_ts"] == "timestamp"
    assert declared["bronze.open_meteo_daily"]["location_id"] == "string"
    for table in (
        "stockout_risk.fact_stockout_risk",  # a SQL step of the mart job
        "stockout_risk.fact_stockout_risk_store",  # a notebook step of the mart job
        "silver.sim_inventory_daily",
        "ops.ingest_watermarks",
        "ops.dq_results",
        "conformed.dim_date",
    ):
        assert table in declared

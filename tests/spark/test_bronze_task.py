import pytest

from stockout_radar.bronze import M5_SOURCES, SOURCES
from stockout_radar.tasks import main

pytestmark = pytest.mark.spark


def _run(synthetic_root, tmp_path, run_id):
    return main(
        [
            "--task", "bronze_m5",
            "--env", "dev",
            "--catalog", "spark_catalog",
            "--run-id", run_id,
            "--landing-root", str(synthetic_root),
            "--checkpoint-root", str(tmp_path / "checkpoints"),
            "--no-autoloader",
        ]
    )  # fmt: skip


def test_bronze_m5_task_fills_tables_and_records_runs(spark, names, tmp_path, synthetic_root):
    for source in SOURCES.values():
        spark.sql(f"DROP TABLE IF EXISTS {names.table('bronze', source.table)}")
    spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', 'pipeline_runs')}")

    assert _run(synthetic_root, tmp_path, "first") == 0
    total = sum(spark.table(names.table("bronze", name)).count() for name in M5_SOURCES)
    assert total > 0

    assert _run(synthetic_root, tmp_path, "second") == 0
    runs = spark.sql(
        f"SELECT run_id, status, rows_out FROM {names.table('ops', 'pipeline_runs')} "
        "WHERE task_name = 'bronze_m5' ORDER BY started_ts"
    ).collect()
    assert [(row[0], row[1], row[2]) for row in runs] == [
        ("first", "success", total),
        ("second", "success", 0),
    ]

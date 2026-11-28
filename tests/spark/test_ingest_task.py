import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from stockout_radar.ingest import IngestError
from stockout_radar.tasks import TaskContext, ingest_weather

pytestmark = pytest.mark.spark


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else "unavailable"

    def json(self):
        return self._payload


def ok_get(url, timeout=None):
    query = parse_qs(urlparse(url).query)
    start = date.fromisoformat(query["start_date"][0])
    end = date.fromisoformat(query["end_date"][0])
    days = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return FakeResponse(
        200,
        {
            "daily": {
                "time": days,
                "temperature_2m_max": [20.0] * len(days),
                "temperature_2m_min": [10.0] * len(days),
                "precipitation_sum": [0.0] * len(days),
            }
        },
    )


def unavailable_get(url, timeout=None):
    return FakeResponse(503)


@pytest.fixture
def ctx(spark, names, tmp_path):
    for table in ("silver.sales_daily", "ops.ingest_watermarks", "ops.pipeline_runs"):
        spark.sql(f"DROP TABLE IF EXISTS {names.table(*table.split('.'))}")
    spark.sql(f"CREATE TABLE {names.table('silver', 'sales_daily')} (sales_date DATE) USING DELTA")
    spark.sql(
        f"INSERT INTO {names.table('silver', 'sales_daily')} VALUES "
        "(DATE'2014-06-28'), (DATE'2014-06-30'), (DATE'2014-06-29')"
    )
    return TaskContext(
        spark=spark,
        names=names,
        env="dev",
        run_id="test",
        as_of_date=None,
        landing_root=str(tmp_path / "landing"),
        checkpoint_root=str(tmp_path / "checkpoints"),
        autoloader=False,
    )


def _files(ctx):
    return sorted(Path(ctx.landing_root).rglob("*.json"))


def test_ingest_weather_writes_files_and_advances_watermark(ctx):
    written = ingest_weather(ctx, get=ok_get)

    assert written == 3
    files = _files(ctx)
    assert len(files) == 3
    assert {path.parent.name for path in files} == {"los_angeles", "houston", "milwaukee"}
    assert all(path.name == "2014-04-26_2014-06-30.json" for path in files)
    marks = ctx.spark.sql(
        f"SELECT location_id, last_loaded_date FROM {ctx.names.table('ops', 'ingest_watermarks')}"
    ).collect()
    assert {row[0]: row[1] for row in marks} == dict.fromkeys(
        ("los_angeles", "houston", "milwaukee"), date(2014, 6, 30)
    )

    assert ingest_weather(ctx, get=ok_get) == 0
    assert len(_files(ctx)) == 3


def test_watermark_unchanged_on_failure(ctx, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda seconds: None)  # the client's retry back-off
    with pytest.raises(IngestError):
        ingest_weather(ctx, get=unavailable_get)

    watermarks = ctx.names.table("ops", "ingest_watermarks")
    assert ctx.spark.sql(f"SELECT * FROM {watermarks}").count() == 0
    runs = ctx.spark.sql(
        f"SELECT task_name, status FROM {ctx.names.table('ops', 'pipeline_runs')}"
    ).collect()
    assert [(row[0], row[1]) for row in runs] == [("ingest_weather", "failed")]

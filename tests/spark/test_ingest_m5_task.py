from pathlib import Path

import pytest
from m5_mini import write_kaggle_zip

from lakehouse.runtime import TaskContext
from sources.m5 import KaggleError, ingest_m5

pytestmark = pytest.mark.spark

SIGNED = "https://storage.googleapis.com/signed/m5.zip"
BACKFILL = ("sales_wide/sales_wide.csv", "calendar/calendar.csv", "sell_prices/sell_prices.csv")


class FakeResponse:
    def __init__(self, status_code, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = ""
        self._body = body

    def iter_content(self, chunk_size):
        yield self._body

    def close(self):
        pass


class FakeKaggle:
    """Kaggle's download: a 302 to a signed URL that serves the zip. Counts the downloads."""

    def __init__(self, archive: Path, refuse: bool = False):
        self.archive = archive
        self.refuse = refuse
        self.downloads = 0

    def __call__(self, url, headers=None, stream=False, allow_redirects=True, timeout=None):
        if url == SIGNED:
            self.downloads += 1
            return FakeResponse(200, body=self.archive.read_bytes())
        if self.refuse:
            return FakeResponse(401)
        return FakeResponse(302, {"Location": SIGNED})


@pytest.fixture
def kaggle(m5_mini, tmp_path):
    return FakeKaggle(write_kaggle_zip(m5_mini, tmp_path / "kaggle.zip"))


@pytest.fixture
def ctx(spark, names, tmp_path):
    spark.sql(f"DROP TABLE IF EXISTS {names.table('ops', 'pipeline_runs')}")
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


def _token(env):
    assert env == "dev"
    return "fake-token"


def _landing(ctx):
    return Path(ctx.landing_root) / "m5"


def test_writes_the_subset_where_bronze_reads_and_stages_the_feed(ctx, kaggle):
    assert ingest_m5(ctx, get=kaggle, token=_token) == 8

    landing = _landing(ctx)
    written = sorted(p.relative_to(landing).as_posix() for p in landing.rglob("*") if p.is_file())
    assert written == sorted(
        [
            "raw/m5-forecasting-accuracy.zip",
            *BACKFILL,
            "_holdout/sales_holdout.csv",
            *(f"_feed/week={n}/sales_feed_week_{n}.csv" for n in range(1, 5)),
        ]
    )
    wide = (landing / "sales_wide/sales_wide.csv").read_text().splitlines()
    assert wide[0].startswith("id,item_id,dept_id,cat_id,store_id,state_id,d_1184")
    assert len(wide) == 1 + 2 * 4  # two stores, four FOODS_3 items
    feed = (landing / "_feed/week=1/sales_feed_week_1.csv").read_text().splitlines()
    assert feed[0] == "store_id,item_id,date,units" and len(feed) == 1 + 2 * 4 * 7
    assert not (landing / "sales_feed").exists()  # nothing is released until `make replay`

    runs = ctx.spark.sql(
        f"SELECT task_name, status, rows_out FROM {ctx.names.table('ops', 'pipeline_runs')}"
    ).collect()
    assert [tuple(row) for row in runs] == [("ingest_m5", "success", 8)]


def test_a_second_run_downloads_nothing_and_changes_nothing(ctx, kaggle):
    ingest_m5(ctx, get=kaggle, token=_token)
    before = {p: p.read_bytes() for p in _landing(ctx).rglob("*") if p.is_file()}
    assert kaggle.downloads == 1

    def never(*args, **kwargs):
        raise AssertionError("a re-run must not call Kaggle")

    def no_token(env):
        raise AssertionError("a re-run must not read the secret")

    assert ingest_m5(ctx, get=never, token=no_token) == 0
    assert {p: p.read_bytes() for p in _landing(ctx).rglob("*") if p.is_file()} == before


def test_a_missing_feed_week_is_rebuilt_from_the_zip_already_downloaded(ctx, kaggle):
    ingest_m5(ctx, get=kaggle, token=_token)
    week_3 = _landing(ctx) / "_feed/week=3/sales_feed_week_3.csv"
    week_3.unlink()

    assert ingest_m5(ctx, get=kaggle, token=_token) == 8
    assert week_3.is_file()
    assert kaggle.downloads == 1


def test_a_refused_token_fails_the_task_and_writes_no_data(ctx, m5_mini, tmp_path):
    refusing = FakeKaggle(write_kaggle_zip(m5_mini, tmp_path / "k.zip"), refuse=True)

    with pytest.raises(KaggleError, match="kaggle_api_token"):
        ingest_m5(ctx, get=refusing, token=_token)

    assert not list(_landing(ctx).rglob("*.csv"))
    runs = ctx.spark.sql(
        f"SELECT task_name, status FROM {ctx.names.table('ops', 'pipeline_runs')}"
    ).collect()
    assert [tuple(row) for row in runs] == [("ingest_m5", "failed")]

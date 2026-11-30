import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from lakehouse.runtime import TaskContext, tracked
from sources.m5.kaggle import SECRET_KEY, download_competition
from sources.m5.subset import FEED_WEEKS, landing_path, read_raw, subset, write_csv

log = logging.getLogger(__name__)

COMPETITION = "m5-forecasting-accuracy"
ARCHIVE = f"raw/{COMPETITION}.zip"
# What the bronze streams read, and the staged weekly feed: when all of these exist, nothing to do.
REQUIRED = (
    "sales_wide",
    "calendar",
    "sell_prices",
    *(f"feed_week_{n}" for n in range(1, FEED_WEEKS + 1)),
)


def _kaggle_token(env: str) -> str:
    """The Kaggle API token from the environment's secret scope (DECISIONS #67)."""
    # Only exists on Databricks, so it is imported here.
    from databricks.sdk.runtime import dbutils  # noqa: PLC0415

    return dbutils.secrets.get(scope=f"supply_chain_{env}", key=SECRET_KEY)


def _landing_dir(ctx: TaskContext) -> Path:
    if ctx.landing_root:
        return Path(ctx.landing_root) / "m5"
    return Path(ctx.names.volume("landing", "m5"))


def _ingest(ctx: TaskContext, get: Callable[..., Any], token: Callable[[str], str]) -> int:
    landing = _landing_dir(ctx)
    missing = [name for name in REQUIRED if not (landing / landing_path(name)).is_file()]
    if not missing:
        log.info("M5 files are already in %s; nothing to download", landing)
        return 0
    log.info("M5 files missing in %s: %s", landing, ", ".join(missing))

    archive = landing / ARCHIVE
    if archive.is_file():
        log.info("Reusing the downloaded %s", archive)
    else:
        log.info("Downloading %s from Kaggle", COMPETITION)
        download_competition(
            COMPETITION, token(ctx.env), archive, scope=f"supply_chain_{ctx.env}", get=get
        )
    tables = subset(*read_raw(archive))
    for name, table in tables.items():
        write_csv(table, landing / landing_path(name))
        log.info("Wrote %s (%s rows)", landing_path(name), f"{len(table):,}")
    return len(tables)


def ingest_m5(
    ctx: TaskContext,
    get: Callable[..., Any] = requests.get,
    token: Callable[[str], str] = _kaggle_token,
) -> int:
    """Download the M5 files from Kaggle and write the subset into the landing volume.

    Returns the number of files written, 0 when they are all there already. The backfill,
    calendar and prices land where the bronze streams read; the weekly feed is staged in `_feed`
    and the holdout in `_holdout`. `get` and `token` are injectable for tests.
    """
    return tracked(ctx, "ingest_m5", lambda: _ingest(ctx, get, token))

from collections.abc import Callable

from lakehouse.runtime import TaskContext
from sources.m5.bronze import SOURCES
from sources.m5.declared import DECLARED
from sources.m5.ingest import ingest_m5
from sources.m5.kaggle import KaggleError, download_competition
from sources.m5.reconcile import reconcile_backfill
from sources.m5.rules import RULES
from sources.m5.subset import (
    DEPARTMENT,
    FIRST_DAY,
    LAST_DAY,
    landing_path,
    read_raw,
    subset,
    write_csv,
)
from sources.m5.tables import KEYS, TABLES
from sources.m5.tasks import bronze_m5, reconcile, silver_reference, silver_sales_daily
from sources.m5.transforms import (
    calendar_days,
    flag_known,
    item_prices_weekly,
    items,
    sales_from_feed,
    sales_from_wide,
    stores,
)

TASKS: dict[str, Callable[[TaskContext], int]] = {
    "ingest_m5": ingest_m5,
    "bronze_m5": bronze_m5,
    "silver_reference": silver_reference,
    "silver_sales_daily": silver_sales_daily,
    "reconcile": reconcile,
}

__all__ = [
    "DECLARED",
    "DEPARTMENT",
    "FIRST_DAY",
    "KEYS",
    "LAST_DAY",
    "RULES",
    "SOURCES",
    "TABLES",
    "TASKS",
    "KaggleError",
    "calendar_days",
    "download_competition",
    "flag_known",
    "ingest_m5",
    "item_prices_weekly",
    "items",
    "landing_path",
    "read_raw",
    "reconcile_backfill",
    "sales_from_feed",
    "sales_from_wide",
    "stores",
    "subset",
    "write_csv",
]

"""Cut the Kaggle M5 files down to the Stockout Radar subset and split it for the pipeline.

`subset` is pure pandas: it takes the three Kaggle tables and returns the backfill, the four weekly
feed files and the holdout. `read_raw` reads the tables from Kaggle's zip, `write_csv` writes one
table. The output is byte-identical between runs.
"""

import zipfile
from pathlib import Path

import pandas as pd

RAW_FILES = ("sales_train_evaluation.csv", "calendar.csv", "sell_prices.csv")
DEPARTMENT = "FOODS_3"
ID_COLUMNS = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]
FIRST_DAY = 1184  # 2014-04-26
LAST_WIDE_DAY = 1885  # the legacy backfill ends here; the weekly feed continues
LAST_RANKED_DAY = 1913  # the replay "today", 2016-04-24; ranking and feed stop here
LAST_DAY = 1941  # the holdout ends here
FEED_WEEKS = 4
LONG_COLUMNS = ["store_id", "item_id", "date", "units"]


def _day_codes(first: int, last: int) -> list[str]:
    return [f"d_{n}" for n in range(first, last + 1)]


def _long(wide: pd.DataFrame, day_codes: list[str], dates: pd.Series) -> pd.DataFrame:
    """Melt day columns into `store_id, item_id, date, units`, sorted by store, item, date."""
    long = wide.melt(
        id_vars=["store_id", "item_id"], value_vars=day_codes, var_name="d", value_name="units"
    )
    long["date"] = long["d"].map(dates)
    long["units"] = long["units"].astype("int64")
    return long.sort_values(["store_id", "item_id", "date"])[LONG_COLUMNS].reset_index(drop=True)


def subset(
    sales: pd.DataFrame, calendar: pd.DataFrame, prices: pd.DataFrame, top_n: int = 150
) -> dict[str, pd.DataFrame]:
    """Return the output tables by name: sales_wide, feed_week_1..4, calendar, sell_prices, holdout.

    Keeps department FOODS_3, all stores, and the `top_n` items by units over d_1184..d_1913.
    """
    foods = sales[sales["dept_id"] == DEPARTMENT]
    ranked_days = _day_codes(FIRST_DAY, LAST_RANKED_DAY)
    units = foods.groupby("item_id")[ranked_days].sum().sum(axis=1)
    # Ties break on item_id so the choice never depends on row order.
    top_items = units.reset_index(name="units").sort_values(
        ["units", "item_id"], ascending=[False, True]
    )
    chosen = foods[foods["item_id"].isin(top_items["item_id"].head(top_n))]
    chosen = chosen.sort_values(["store_id", "item_id"]).reset_index(drop=True)

    day_number = calendar["d"].str.removeprefix("d_").astype(int)
    window = calendar[day_number.between(FIRST_DAY, LAST_DAY)]
    window = window.assign(_n=day_number).sort_values("_n").drop(columns="_n")
    dates = window.set_index("d")["date"]

    out = {"sales_wide": chosen[ID_COLUMNS + _day_codes(FIRST_DAY, LAST_WIDE_DAY)]}
    for week in range(1, FEED_WEEKS + 1):
        first = LAST_WIDE_DAY + 1 + 7 * (week - 1)
        out[f"feed_week_{week}"] = _long(chosen, _day_codes(first, first + 6), dates)
    out["calendar"] = window.reset_index(drop=True)

    pairs = chosen[["store_id", "item_id"]]
    in_range = prices["wm_yr_wk"].between(window["wm_yr_wk"].min(), window["wm_yr_wk"].max())
    kept = prices[in_range].merge(pairs, on=["store_id", "item_id"])
    out["sell_prices"] = kept.sort_values(["store_id", "item_id", "wm_yr_wk"]).reset_index(
        drop=True
    )
    out["holdout"] = _long(chosen, _day_codes(LAST_RANKED_DAY + 1, LAST_DAY), dates)
    return out


def landing_path(name: str) -> str:
    """Where table `name` of `subset` goes, relative to the `landing.m5` volume.

    The backfill, calendar and prices go where the bronze streams read them. The weekly feed is
    staged in `_feed`, outside every stream, until `make replay` releases a week into `sales_feed`;
    the holdout is kept for evaluation and read by nothing.
    """
    if name.startswith("feed_week_"):
        week = name.removeprefix("feed_week_")
        return f"_feed/week={week}/sales_feed_week_{week}.csv"
    paths = {
        "sales_wide": "sales_wide/sales_wide.csv",
        "calendar": "calendar/calendar.csv",
        "sell_prices": "sell_prices/sell_prices.csv",
        "holdout": "_holdout/sales_holdout.csv",
    }
    return paths[name]


def read_raw(archive: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read sales (only the columns `subset` needs), calendar and prices from Kaggle's zip."""
    day_columns = _day_codes(FIRST_DAY, LAST_DAY)
    with zipfile.ZipFile(archive) as zipped:
        missing = [name for name in RAW_FILES if name not in zipped.namelist()]
        if missing:
            raise ValueError(f"{archive.name} does not contain {', '.join(missing)}")
        with zipped.open("sales_train_evaluation.csv") as file:
            sales = pd.read_csv(
                file,
                usecols=ID_COLUMNS + day_columns,
                dtype=dict.fromkeys(day_columns, "int32"),
            )
        with zipped.open("calendar.csv") as file:
            calendar = pd.read_csv(file)
        with zipped.open("sell_prices.csv") as file:
            prices = pd.read_csv(
                file,
                dtype={
                    "store_id": "category",
                    "item_id": "category",
                    "wm_yr_wk": "int32",
                    "sell_price": "float64",
                },
            )
    return sales, calendar, prices


def write_csv(table: pd.DataFrame, path: Path) -> None:
    """Write `table` the way every landing file is written: LF line ends, prices with 2 decimals."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # A hidden name (Auto Loader skips it), renamed when complete: `path` is never half written.
    partial = path.with_name(f".{path.name}.partial")
    table.to_csv(partial, index=False, lineterminator="\n", float_format="%.2f")
    partial.replace(path)

"""Cut the Kaggle M5 files down to the Stockout Radar subset and split it for the pipeline.

Reads `sales_train_evaluation.csv`, `calendar.csv` and `sell_prices.csv` from `--raw-dir`
and writes the landing files, the four weekly feed files and the holdout to `--out-dir`.
The output is byte-identical between runs. Run it through `make data`.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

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


def _output_path(out_dir: Path, name: str) -> Path:
    if name.startswith("feed_week_"):
        week = name.removeprefix("feed_week_")
        return out_dir / "feed" / f"week={week}" / f"sales_feed_week_{week}.csv"
    folders = {
        "sales_wide": "landing/sales_wide/sales_wide.csv",
        "calendar": "landing/calendar/calendar.csv",
        "sell_prices": "landing/sell_prices/sell_prices.csv",
        "holdout": "holdout/sales_holdout.csv",
    }
    return out_dir / folders[name]


def _read_raw(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    for name in ("sales_train_evaluation.csv", "calendar.csv", "sell_prices.csv"):
        if not (raw_dir / name).is_file():
            sys.exit(f"{raw_dir / name} not found; run make data")
    day_columns = _day_codes(FIRST_DAY, LAST_DAY)
    sales = pd.read_csv(
        raw_dir / "sales_train_evaluation.csv",
        usecols=ID_COLUMNS + day_columns,
        dtype=dict.fromkeys(day_columns, "int32"),
    )
    calendar = pd.read_csv(raw_dir / "calendar.csv")
    prices = pd.read_csv(
        raw_dir / "sell_prices.csv",
        dtype={
            "store_id": "category",
            "item_id": "category",
            "wm_yr_wk": "int32",
            "sell_price": "float64",
        },
    )
    return sales, calendar, prices


def write_tables(tables: dict[str, pd.DataFrame], out_dir: Path) -> list[tuple[Path, int, int]]:
    """Write each table to its landing path under `out_dir`; return (path, rows, bytes) per file."""
    written = []
    for name, table in tables.items():
        path = _output_path(out_dir, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(path, index=False, lineterminator="\n", float_format="%.2f")
        written.append((path, len(table), path.stat().st_size))
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=Path("data/m5/raw"))
    parser.add_argument("--out-dir", type=Path, default=Path("data/m5"))
    args = parser.parse_args(argv)

    tables = subset(*_read_raw(args.raw_dir))
    total_bytes = 0
    for path, rows, size in write_tables(tables, args.out_dir):
        total_bytes += size
        print(f"{path}: {rows:,} rows, {size / 1e6:.2f} MB")
    print(f"total: {total_bytes / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

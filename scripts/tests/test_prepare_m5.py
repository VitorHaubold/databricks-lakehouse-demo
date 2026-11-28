import pandas as pd
import prepare_m5
from prepare_m5 import subset

ID_COLUMNS = ["id", "item_id", "dept_id", "cat_id", "store_id", "state_id"]


def test_subset_shapes(m5_mini):
    out = subset(*m5_mini, top_n=3)
    assert list(out["sales_wide"].columns[:6]) == ID_COLUMNS
    assert out["sales_wide"].columns[6] == "d_1184" and out["sales_wide"].columns[-1] == "d_1885"
    assert len(out["sales_wide"]) == 2 * 3  # stores x top items
    assert set(out["sales_wide"]["dept_id"]) == {"FOODS_3"}
    assert [len(out[f"feed_week_{n}"]) for n in range(1, 5)] == [2 * 3 * 7] * 4
    assert list(out["feed_week_1"].columns) == ["store_id", "item_id", "date", "units"]
    assert out["feed_week_1"]["date"].min() == "2016-03-28"
    assert out["feed_week_4"]["date"].max() == "2016-04-24"
    assert out["calendar"]["d"].iloc[0] == "d_1184" and out["calendar"]["d"].iloc[-1] == "d_1941"
    assert len(out["calendar"]) == 758


def test_top_items_ranked_by_units_in_window(m5_mini):
    sales = m5_mini[0]
    day_columns = [c for c in sales.columns if c.startswith("d_")]
    # Traps: over all days FOODS_3_004 and FOODS_3_003 sell the most, but outside d_1184..d_1913.
    overall = sales.groupby("item_id")[day_columns].sum().sum(axis=1)
    assert overall["FOODS_3_004"] > overall["FOODS_3_001"]
    assert overall["FOODS_3_003"] > overall["FOODS_3_001"]
    assert set(subset(*m5_mini, top_n=2)["sales_wide"]["item_id"]) == {
        "FOODS_3_001",
        "FOODS_3_002",
    }
    assert set(subset(*m5_mini, top_n=3)["sales_wide"]["item_id"]) == {
        "FOODS_3_001",
        "FOODS_3_002",
        "FOODS_3_003",
    }


def test_prices_filtered_to_subset_and_range(m5_mini):
    out = subset(*m5_mini, top_n=3)
    prices = out["sell_prices"]
    pairs = set(zip(prices["store_id"], prices["item_id"], strict=True))
    wide = out["sales_wide"]
    assert pairs == set(zip(wide["store_id"], wide["item_id"], strict=True))
    assert prices["wm_yr_wk"].min() == out["calendar"]["wm_yr_wk"].min() == 11270
    assert prices["wm_yr_wk"].max() == out["calendar"]["wm_yr_wk"].max() == 11378
    assert len(prices) == 2 * 3 * (11378 - 11270 + 1)


def test_holdout_is_long_and_covers_d1914_to_d1941(m5_mini):
    sales = m5_mini[0]
    holdout = subset(*m5_mini, top_n=3)["holdout"]
    assert list(holdout.columns) == ["store_id", "item_id", "date", "units"]
    assert len(holdout) == 2 * 3 * 28
    assert holdout["date"].min() == "2016-04-25" and holdout["date"].max() == "2016-05-22"
    row = holdout.iloc[0]
    source = sales[(sales["store_id"] == row["store_id"]) & (sales["item_id"] == row["item_id"])]
    assert row["units"] == source["d_1914"].iloc[0]


def test_output_is_deterministic(m5_mini, tmp_path):
    sales, calendar, prices = m5_mini
    raw = tmp_path / "raw"
    raw.mkdir()
    sales.to_csv(raw / "sales_train_evaluation.csv", index=False)
    calendar.to_csv(raw / "calendar.csv", index=False)
    prices.to_csv(raw / "sell_prices.csv", index=False)

    for run in ("a", "b"):
        assert prepare_m5.main(["--raw-dir", str(raw), "--out-dir", str(tmp_path / run)]) == 0

    files_a = sorted(
        p.relative_to(tmp_path / "a").as_posix() for p in (tmp_path / "a").rglob("*.csv")
    )
    files_b = sorted(
        p.relative_to(tmp_path / "b").as_posix() for p in (tmp_path / "b").rglob("*.csv")
    )
    assert (
        files_a
        == files_b
        == [
            "feed/week=1/sales_feed_week_1.csv",
            "feed/week=2/sales_feed_week_2.csv",
            "feed/week=3/sales_feed_week_3.csv",
            "feed/week=4/sales_feed_week_4.csv",
            "holdout/sales_holdout.csv",
            "landing/calendar/calendar.csv",
            "landing/sales_wide/sales_wide.csv",
            "landing/sell_prices/sell_prices.csv",
        ]
    )
    for name in files_a:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    prices_text = (tmp_path / "a/landing/sell_prices/sell_prices.csv").read_text().splitlines()
    assert prices_text[0] == "store_id,item_id,wm_yr_wk,sell_price"
    assert len(prices_text[1].split(",")[-1].split(".")[1]) == 2
    assert (
        pd.read_csv(tmp_path / "a/feed/week=1/sales_feed_week_1.csv")["date"].iloc[0]
        == "2016-03-28"
    )

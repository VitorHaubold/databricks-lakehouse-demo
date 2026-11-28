import datetime as dt

import numpy as np
import pandas as pd
import pytest

from stockout_radar.simulation import (
    INVENTORY_SCHEMA,
    PURCHASE_ORDER_SCHEMA,
    SimParams,
    simulate_inventory,
    simulate_purchase_orders,
)

START = dt.date(2025, 1, 1)  # a Wednesday


def make_sales(days: int, item_id: str = "FOODS_1_001", seed: int = 7, mean: float = 6.0):
    rng = np.random.default_rng(seed)
    units = rng.poisson(mean, size=days)
    return pd.DataFrame(
        {
            "store_id": "CA_1",
            "item_id": item_id,
            "sales_date": [START + dt.timedelta(days=i) for i in range(days)],
            "units_sold": units,
        }
    )


@pytest.fixture
def series():
    return make_sales(120)


@pytest.fixture
def series_long():
    return make_sales(730, seed=11, mean=9.0)


@pytest.fixture
def two_series():
    return make_sales(120, item_id="FOODS_1_001"), make_sales(120, item_id="FOODS_1_002")


@pytest.fixture
def zero_series():
    frame = make_sales(60)
    frame["units_sold"] = 0
    return frame


def test_inventory_balances_every_day(series):
    inv = simulate_inventory(series)
    assert len(inv) == len(series)
    flow = inv["opening_units"] + inv["received_units"] - inv["sold_units"]
    assert (flow == inv["closing_units"]).all()
    assert (inv["closing_units"] >= 0).all()
    assert (inv["sold_units"] + inv["lost_sales_units"] == series["units_sold"].to_numpy()).all()
    # Stock carries over from one day to the next.
    assert (inv["opening_units"].to_numpy()[1:] == inv["closing_units"].to_numpy()[:-1]).all()


def test_deterministic_per_series(series):
    pd.testing.assert_frame_equal(simulate_inventory(series), simulate_inventory(series))
    pd.testing.assert_frame_equal(
        simulate_purchase_orders(series), simulate_purchase_orders(series)
    )


def test_different_series_get_different_draws(two_series):
    first, second = two_series
    orders_a = simulate_purchase_orders(first)
    orders_b = simulate_purchase_orders(second)
    lead_a = (orders_a["expected_arrival_date"] - orders_a["order_date"]).iloc[0]
    lead_b = (orders_b["expected_arrival_date"] - orders_b["order_date"]).iloc[0]
    differs = lead_a != lead_b or not (
        simulate_inventory(first)[["opening_units", "received_units"]].equals(
            simulate_inventory(second)[["opening_units", "received_units"]]
        )
    )
    assert differs


def test_extending_sales_keeps_history(series):
    short, longer = series.iloc[:100], series.iloc[:107]
    inv_short, inv_longer = simulate_inventory(short), simulate_inventory(longer)
    pd.testing.assert_frame_equal(inv_short, inv_longer.iloc[:100])

    cutoff = short["sales_date"].max()
    orders_short = simulate_purchase_orders(short)
    orders_longer = simulate_purchase_orders(longer)
    within = orders_longer[orders_longer["order_date"] <= cutoff].reset_index(drop=True)
    pd.testing.assert_frame_equal(orders_short.reset_index(drop=True), within)


def test_orders_only_on_review_day(series):
    orders = simulate_purchase_orders(series)
    assert len(orders) > 0
    assert all(d.weekday() == 0 for d in orders["order_date"])
    assert (orders["qty_ordered"] > 0).all()
    assert orders["po_id"].is_unique
    wednesday = simulate_purchase_orders(series, SimParams(review_weekday=2))
    assert len(wednesday) > 0
    assert all(d.weekday() == 2 for d in wednesday["order_date"])


def test_delay_marks_late_arrivals(series_long):
    orders = simulate_purchase_orders(series_long)
    late = orders["actual_arrival_date"] > orders["expected_arrival_date"]
    assert (orders["is_delayed"] == late).all()
    assert orders["is_delayed"].any()
    delays = (orders["actual_arrival_date"] - orders["expected_arrival_date"])[late]
    assert all(3 <= d.days <= 7 for d in delays)
    assert not orders["is_delayed"].all()


def test_zero_demand_series_never_orders_or_loses(zero_series):
    assert simulate_purchase_orders(zero_series).empty
    inv = simulate_inventory(zero_series)
    assert (inv["lost_sales_units"] == 0).all()
    assert (inv["received_units"] == 0).all()


def test_labels_simulated(series):
    assert set(simulate_inventory(series)["data_source"]) == {"SIMULATED"}
    assert set(simulate_purchase_orders(series)["data_source"]) == {"SIMULATED"}


def test_rejects_two_series_in_one_frame(two_series):
    mixed = pd.concat(two_series)
    with pytest.raises(ValueError, match="one"):
        simulate_inventory(mixed)
    with pytest.raises(ValueError, match="one"):
        simulate_purchase_orders(mixed)


def test_schemas_match_output_columns(series):
    inv_cols = [part.split()[0] for part in INVENTORY_SCHEMA.split(", ")]
    po_cols = [part.split()[0] for part in PURCHASE_ORDER_SCHEMA.split(", ")]
    assert list(simulate_inventory(series).columns) == inv_cols
    assert list(simulate_purchase_orders(series).columns) == po_cols
    assert list(simulate_inventory(series.iloc[:0]).columns) == inv_cols
    assert simulate_purchase_orders(series.iloc[:0]).empty

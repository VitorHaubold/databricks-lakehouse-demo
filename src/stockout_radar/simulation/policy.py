"""Weekly-review (s, S) inventory simulation for one store/item series."""

import datetime as dt
import math
import zlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

DATA_SOURCE = "SIMULATED"
REVIEW_DAYS = 7
WARM_START_DAYS = 7

INVENTORY_COLUMNS = [
    "store_id",
    "item_id",
    "inventory_date",
    "opening_units",
    "received_units",
    "sold_units",
    "lost_sales_units",
    "closing_units",
    "data_source",
]
PURCHASE_ORDER_COLUMNS = [
    "po_id",
    "store_id",
    "item_id",
    "order_date",
    "qty_ordered",
    "expected_arrival_date",
    "actual_arrival_date",
    "is_delayed",
    "data_source",
]
INVENTORY_SCHEMA = (
    "store_id STRING, item_id STRING, inventory_date DATE, opening_units INT, "
    "received_units INT, sold_units INT, lost_sales_units INT, closing_units INT, "
    "data_source STRING"
)
PURCHASE_ORDER_SCHEMA = (
    "po_id STRING, store_id STRING, item_id STRING, order_date DATE, qty_ordered INT, "
    "expected_arrival_date DATE, actual_arrival_date DATE, is_delayed BOOLEAN, "
    "data_source STRING"
)
_INT_COLUMNS = {
    "opening_units",
    "received_units",
    "sold_units",
    "lost_sales_units",
    "closing_units",
    "qty_ordered",
}


@dataclass(frozen=True)
class SimParams:
    review_weekday: int = 0  # Monday
    lead_time_days: tuple[int, int] = (2, 5)
    delay_probability: float = 0.05
    delay_days: tuple[int, int] = (3, 7)
    safety_z: float = 1.0
    window_days: int = 28


def _series_from(sales: pd.DataFrame) -> tuple[str, str, list[dt.date], np.ndarray]:
    """Validate one series and return store, item, sorted dates and units."""
    pairs = sales[["store_id", "item_id"]].drop_duplicates()
    if len(pairs) > 1:
        raise ValueError("sales must hold one (store_id, item_id) series per call")
    if sales.empty:
        return "", "", [], np.zeros(0, dtype=np.int64)
    ordered = sales.assign(sales_date=pd.to_datetime(sales["sales_date"])).sort_values("sales_date")
    dates = pd.DatetimeIndex(ordered["sales_date"])
    if dates.has_duplicates:
        raise ValueError("sales has duplicate sales_date values")
    if (dates[1:] - dates[:-1] != pd.Timedelta(days=1)).any():
        raise ValueError("sales_date must cover every day without gaps")
    return (
        str(pairs["store_id"].iloc[0]),
        str(pairs["item_id"].iloc[0]),
        [d.date() for d in dates],
        ordered["units_sold"].to_numpy(dtype=np.int64),
    )


def _targets(history: np.ndarray, lead: int, params: SimParams) -> tuple[int, int]:
    """Reorder point s (review period plus lead time) and order-up-to level S."""
    mean = float(history.mean()) if len(history) else 0.0
    std = float(history.std()) if len(history) else 0.0
    cover = REVIEW_DAYS + lead
    reorder_point = math.ceil(mean * cover + params.safety_z * std * math.sqrt(cover))
    return reorder_point, reorder_point + math.ceil(mean * REVIEW_DAYS)


def _run(sales: pd.DataFrame, params: SimParams) -> tuple[list[tuple], list[tuple]]:
    """Simulate day by day; return inventory rows and purchase-order rows."""
    store_id, item_id, dates, units = _series_from(sales)
    if not dates:
        return [], []
    rng = np.random.default_rng(zlib.crc32(f"{store_id}|{item_id}".encode()))
    lead = int(rng.integers(params.lead_time_days[0], params.lead_time_days[1] + 1))
    demand = units.tolist()

    closing = _targets(units[:WARM_START_DAYS], lead, params)[1]
    pending: dict[int, int] = {}  # arrival day index -> units still on the way
    inventory, orders = [], []
    for t, day in enumerate(dates):
        opening = closing
        received = pending.pop(t, 0)
        sold = min(demand[t], opening + received)
        closing = opening + received - sold
        inventory.append(
            (
                store_id,
                item_id,
                day,
                opening,
                received,
                sold,
                demand[t] - sold,
                closing,
                DATA_SOURCE,
            )
        )
        if day.weekday() != params.review_weekday:
            continue
        reorder_point, order_up_to = _targets(
            units[max(0, t - params.window_days) : t], lead, params
        )
        position = closing + sum(pending.values())
        if position > reorder_point or order_up_to <= position:
            continue
        delay = 0
        if rng.random() < params.delay_probability:
            delay = int(rng.integers(params.delay_days[0], params.delay_days[1] + 1))
        qty = order_up_to - position
        pending[t + lead + delay] = pending.get(t + lead + delay, 0) + qty
        arrival = day + dt.timedelta(days=lead)
        orders.append(
            (
                f"{store_id}_{item_id}_{day:%Y%m%d}",
                store_id,
                item_id,
                day,
                qty,
                arrival,
                arrival + dt.timedelta(days=delay),
                delay > 0,
                DATA_SOURCE,
            )
        )
    return inventory, orders


def _frame(rows: list[tuple], columns: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=columns)
    for column in _INT_COLUMNS & set(columns):
        frame[column] = frame[column].astype("int64")
    if "is_delayed" in columns:
        frame["is_delayed"] = frame["is_delayed"].astype(bool)
    return frame


def simulate_inventory(sales: pd.DataFrame, params: SimParams = SimParams()) -> pd.DataFrame:
    """Daily inventory for one store/item series; sales are treated as demand."""
    return _frame(_run(sales, params)[0], INVENTORY_COLUMNS)


def simulate_purchase_orders(
    sales: pd.DataFrame,
    params: SimParams = SimParams(),
) -> pd.DataFrame:
    """Purchase orders placed for one store/item series, including those not yet received."""
    return _frame(_run(sales, params)[1], PURCHASE_ORDER_COLUMNS)

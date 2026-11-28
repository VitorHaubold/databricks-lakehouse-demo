from pyspark.sql import SparkSession

from stockout_radar.config import Names

# Key columns per merged table (DESIGN §7). The two sim_ tables are overwritten, not merged.
KEYS: dict[str, list[str]] = {
    "sales_daily": ["store_id", "item_id", "sales_date"],
    "item_prices_weekly": ["store_id", "item_id", "wm_yr_wk"],
    "calendar_days": ["calendar_date"],
    "weather_daily": ["location_id", "weather_date"],
    "items": ["item_id"],
    "stores": ["store_id"],
}

_STORE = "store_id STRING COMMENT 'M5 store id, for example CA_1'"
_ITEM = "item_id STRING COMMENT 'M5 item id, for example FOODS_3_090'"
_UPDATED = "_updated_ts TIMESTAMP COMMENT 'When the MERGE last inserted or changed the row'"
_SIMULATED = "data_source STRING COMMENT 'Always SIMULATED: this row is not real M5 data'"

_TABLES: dict[str, tuple[str, list[str]]] = {
    "sales_daily": (
        "Units sold per store, item and day: the legacy backfill, overridden by the weekly feed",
        [
            _STORE,
            _ITEM,
            "sales_date DATE COMMENT 'Day of the sales'",
            "units_sold INT COMMENT 'Units sold that day (0 or more)'",
            "record_source STRING COMMENT 'Origin of the row: legacy_backfill or weekly_feed'",
            _UPDATED,
        ],
    ),
    "item_prices_weekly": (
        "Sell price per store, item and Walmart week",
        [
            _STORE,
            _ITEM,
            "wm_yr_wk INT COMMENT 'Walmart week id, for example 11613'",
            "week_start_date DATE COMMENT 'First calendar day of the week'",
            "sell_price DECIMAL(10,2) COMMENT 'Sell price in US dollars that week'",
            _UPDATED,
        ],
    ),
    "calendar_days": (
        "One row per day: M5 day code, Walmart week, events and SNAP days per state",
        [
            "calendar_date DATE COMMENT 'Calendar day'",
            "d_code STRING COMMENT 'M5 day code, for example d_1913'",
            "wm_yr_wk INT COMMENT 'Walmart week id the day belongs to'",
            "day_name STRING COMMENT 'Weekday name, for example Saturday'",
            "event_name_1 STRING COMMENT 'First event of the day, if any'",
            "event_type_1 STRING COMMENT 'Type of the first event (Sporting, Cultural, ...)'",
            "event_name_2 STRING COMMENT 'Second event of the day, if any'",
            "event_type_2 STRING COMMENT 'Type of the second event'",
            "is_snap_ca BOOLEAN COMMENT 'TRUE when SNAP purchases are allowed in California'",
            "is_snap_tx BOOLEAN COMMENT 'TRUE when SNAP purchases are allowed in Texas'",
            "is_snap_wi BOOLEAN COMMENT 'TRUE when SNAP purchases are allowed in Wisconsin'",
            _UPDATED,
        ],
    ),
    "weather_daily": (
        "Daily weather per location from the Open-Meteo archive API",
        [
            "location_id STRING COMMENT 'Weather location, for example los_angeles'",
            "weather_date DATE COMMENT 'Day of the observation (local time of the location)'",
            "state_id STRING COMMENT 'State the location stands for (CA, TX or WI)'",
            "temp_max_c DOUBLE COMMENT 'Daily maximum temperature at 2 m, degrees Celsius'",
            "temp_min_c DOUBLE COMMENT 'Daily minimum temperature at 2 m, degrees Celsius'",
            "precipitation_mm DOUBLE COMMENT 'Daily precipitation sum, millimetres'",
            _UPDATED,
        ],
    ),
    "items": (
        "Items of the M5 subset with their department and category",
        [
            _ITEM,
            "dept_id STRING COMMENT 'M5 department, for example FOODS_3'",
            "category_id STRING COMMENT 'M5 category, for example FOODS'",
            _UPDATED,
        ],
    ),
    "stores": (
        "Stores of the M5 subset with their state and the weather location used for it",
        [
            _STORE,
            "state_id STRING COMMENT 'State of the store (CA, TX or WI)'",
            "weather_location_id STRING COMMENT 'Weather location assumed for the state'",
            _UPDATED,
        ],
    ),
    # Columns copied from simulation.INVENTORY_SCHEMA; silver must not import simulation.
    "sim_inventory_daily": (
        "SIMULATED daily inventory per store and item from an (s, S) policy; not real data",
        [
            _STORE,
            _ITEM,
            "inventory_date DATE COMMENT 'Simulated day'",
            "opening_units INT COMMENT 'Simulated units on hand at the start of the day'",
            "received_units INT COMMENT 'Simulated units received from purchase orders'",
            "sold_units INT COMMENT 'Units sold: the lower of demand and stock (simulated)'",
            "lost_sales_units INT COMMENT 'Simulated demand not served because stock ran out'",
            "closing_units INT COMMENT 'Simulated units on hand at the end of the day'",
            _SIMULATED,
        ],
    ),
    # Columns copied from simulation.PURCHASE_ORDER_SCHEMA.
    "sim_purchase_orders": (
        "SIMULATED purchase orders placed by the (s, S) policy; not real data",
        [
            "po_id STRING COMMENT 'Simulated purchase order id'",
            _STORE,
            _ITEM,
            "order_date DATE COMMENT 'Day the simulated order was placed'",
            "qty_ordered INT COMMENT 'Simulated units ordered'",
            "expected_arrival_date DATE COMMENT 'Order date plus the simulated lead time'",
            "actual_arrival_date DATE COMMENT 'Simulated arrival day, later when delayed'",
            "is_delayed BOOLEAN COMMENT 'TRUE when the simulated order arrived late'",
            _SIMULATED,
        ],
    ),
}


def ensure_silver_tables(spark: SparkSession, names: Names) -> None:
    """Create the eight silver tables with table and column comments when missing."""
    for table, (comment, columns) in _TABLES.items():
        body = ",\n    ".join(columns)
        spark.sql(
            f"CREATE TABLE IF NOT EXISTS {names.table('silver', table)} (\n    {body}\n)"
            f" USING DELTA\nCOMMENT '{comment}'"
        )

from lakehouse.silver import UPDATED_TS, TableSpecs

# Key columns per merged table (DESIGN §7).
KEYS: dict[str, list[str]] = {
    "sales_daily": ["store_id", "item_id", "sales_date"],
    "item_prices_weekly": ["store_id", "item_id", "wm_yr_wk"],
    "calendar_days": ["calendar_date"],
    "items": ["item_id"],
    "stores": ["store_id"],
}

_STORE = "store_id STRING COMMENT 'M5 store id, for example CA_1'"
_ITEM = "item_id STRING COMMENT 'M5 item id, for example FOODS_3_090'"

TABLES: TableSpecs = {
    "sales_daily": (
        "Units sold per store, item and day: the legacy backfill, overridden by the weekly feed",
        [
            _STORE,
            _ITEM,
            "sales_date DATE COMMENT 'Day of the sales'",
            "units_sold INT COMMENT 'Units sold that day (0 or more)'",
            "record_source STRING COMMENT 'Origin of the row: legacy_backfill or weekly_feed'",
            UPDATED_TS,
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
            UPDATED_TS,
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
            UPDATED_TS,
        ],
    ),
    "items": (
        "Items of the M5 subset with their department and category",
        [
            _ITEM,
            "dept_id STRING COMMENT 'M5 department, for example FOODS_3'",
            "category_id STRING COMMENT 'M5 category, for example FOODS'",
            UPDATED_TS,
        ],
    ),
    "stores": (
        "Stores of the M5 subset with their state and the weather location used for it",
        [
            _STORE,
            "state_id STRING COMMENT 'State of the store (CA, TX or WI)'",
            "weather_location_id STRING COMMENT 'Weather location assumed for the state'",
            UPDATED_TS,
        ],
    ),
}

from lakehouse.silver import UPDATED_TS, TableSpecs

KEYS: dict[str, list[str]] = {"weather_daily": ["location_id", "weather_date"]}

TABLES: TableSpecs = {
    "weather_daily": (
        "Daily weather per location from the Open-Meteo archive API",
        [
            "location_id STRING COMMENT 'Weather location, for example los_angeles'",
            "weather_date DATE COMMENT 'Day of the observation (local time of the location)'",
            "state_id STRING COMMENT 'State the location stands for (CA, TX or WI)'",
            "temp_max_c DOUBLE COMMENT 'Daily maximum temperature at 2 m, degrees Celsius'",
            "temp_min_c DOUBLE COMMENT 'Daily minimum temperature at 2 m, degrees Celsius'",
            "precipitation_mm DOUBLE COMMENT 'Daily precipitation sum, millimetres'",
            UPDATED_TS,
        ],
    ),
}

from lakehouse.quality import Rule

RULES: dict[str, tuple[Rule, ...]] = {
    "weather_daily": (
        Rule("keys_not_null", "location_id IS NOT NULL AND weather_date IS NOT NULL"),
        Rule(
            "temperature_in_range",
            "temp_max_c BETWEEN -40 AND 55 AND temp_min_c BETWEEN -50 AND 45"
            " AND temp_min_c <= temp_max_c",
        ),
        Rule("precipitation_in_range", "precipitation_mm BETWEEN 0 AND 500"),
    ),
}

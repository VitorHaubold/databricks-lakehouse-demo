from lakehouse.quality import Rule

_KEYS = "store_id IS NOT NULL AND item_id IS NOT NULL AND sales_date IS NOT NULL"
_KNOWN = "_is_known_store AND _is_known_item"


def _keys(*columns: str) -> Rule:
    return Rule("keys_not_null", " AND ".join(f"{c} IS NOT NULL" for c in columns))


RULES: dict[str, tuple[Rule, ...]] = {
    "sales_daily": (
        Rule("keys_not_null", _KEYS),
        Rule("units_sold_non_negative", "units_sold >= 0"),
        Rule("known_store_and_item", _KNOWN),
    ),
    "item_prices_weekly": (
        _keys("store_id", "item_id", "wm_yr_wk"),
        Rule("sell_price_positive", "sell_price > 0"),
        Rule("known_store_and_item", _KNOWN),
    ),
    "calendar_days": (_keys("calendar_date"),),
    "items": (_keys("item_id"),),
    "stores": (_keys("store_id"),),
}

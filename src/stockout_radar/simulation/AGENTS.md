# simulation

## Purpose
Weekly-review (s, S) inventory simulation for one store/item series, as pure pandas functions. It knows nothing about Spark, table names or where sales come from; the job wraps it in `applyInPandas`.

## Public entry
`__init__.py` exports:
- `SimParams`: frozen dataclass with the policy parameters (defaults below).
- `simulate_inventory(sales, params) -> DataFrame`: daily opening, received, sold, lost and closing units for one series (`store_id, item_id, sales_date, units_sold` in; dates must be consecutive).
- `simulate_purchase_orders(sales, params) -> DataFrame`: purchase orders for the same series, including orders whose arrival is after the last sales date.
- `INVENTORY_SCHEMA`, `PURCHASE_ORDER_SCHEMA`: Spark DDL strings matching the output columns, for `applyInPandas`.

## Depends on
Nothing.

## Must not
- Import Spark, `config`, `requests` or any other module of this repo.
- Do any I/O, read the clock or environment variables.
- Use unseeded randomness. Every draw comes from `default_rng(crc32("store|item"))`, called in a fixed order, so adding days never changes earlier results.

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | Defaults: review on Monday, lead time 2-5 days drawn once per series, 5% of orders delayed 3-7 days, z = 1.0, 28-day demand window. | DESIGN §7: realistic, simple to explain. |
| 2026-11-28 | Reorder point s = ceil(mean*(7+L) + z*std*sqrt(7+L)); order-up-to S = s + ceil(mean*7); mean and population std over the previous 28 days. | Standard periodic-review (s, S): between reviews the stock must cover the review period plus the lead time. |
| 2026-11-28 | Warm start: day 0 opens with S computed from the first 7 days of sales. | The policy needs a starting stock; the first week of demand is the only data available on day 0. |
| 2026-11-28 | Sales are treated as demand; stock received at the start of its actual arrival date. | M5 has no stockout data, so observed sales stand in for demand. |

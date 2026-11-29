# datamarts.stockout_risk

## Purpose
The stockout-risk datamart's Python ETL: the weekly-review (s, S) inventory simulation as pure pandas functions (`simulation.py`), the DDL of the two SIMULATED silver tables it writes, and the tasks `simulate_inventory` and `dq_checks` (which checks this mart's gold and the run's rule results). The simulation knows nothing about Spark, table names or where sales come from; the task wraps it in `applyInPandas`. The mart's gold SQL stays in `sql/gold/` for now.

## Public entry
`__init__.py` exports:
- `TASKS`: `dict[str, Callable[[TaskContext], int]]` with `simulate_inventory` and `dq_checks`.
- `TABLES`: silver table specs of `sim_inventory_daily` and `sim_purchase_orders`.
- `SimParams`: frozen dataclass with the policy parameters (defaults below).
- `simulate_inventory(sales, params) -> DataFrame`: daily opening, received, sold, lost and closing units for one series (`store_id, item_id, sales_date, units_sold` in; dates must be consecutive).
- `simulate_purchase_orders(sales, params) -> DataFrame`: purchase orders for the same series, including orders whose arrival is after the last sales date.
- `INVENTORY_SCHEMA`, `PURCHASE_ORDER_SCHEMA`: Spark DDL strings matching the output columns, for `applyInPandas`.

## Depends on
`lakehouse.config`, `lakehouse.quality`, `lakehouse.silver`, `lakehouse.runtime`; `simulation.py` depends on nothing in this repo.

## Must not
- In `simulation.py`: import Spark, `lakehouse`, `sources`, `requests` or any other module of this repo; do any I/O, read the clock or environment variables; use unseeded randomness. Every draw comes from `default_rng(crc32("store|item"))`, called in a fixed order, so adding days never changes earlier results.
- Import any source or `lakehouse.tasks`.
- Read environment variables or job parameters (`lakehouse.tasks` passes everything in through the `TaskContext`).

## Decisions
| Date | Decision | Reason |
|---|---|---|
| 2026-11-28 | The `sim_inventory_daily` and `sim_purchase_orders` DDL copies the column names and types of `simulation.INVENTORY_SCHEMA` and `PURCHASE_ORDER_SCHEMA`; change both together. | Silver must not import `simulation`; the tables still need comments in DDL. |
| 2026-11-28 | Defaults: review on Monday, lead time 2-5 days drawn once per series, 5% of orders delayed 3-7 days, z = 1.0, 28-day demand window. | DESIGN §7: realistic, simple to explain. |
| 2026-11-28 | Reorder point s = ceil(mean*(7+L) + z*std*sqrt(7+L)); order-up-to S = s + ceil(mean*7); mean and population std over the previous 28 days. | Standard periodic-review (s, S): between reviews the stock must cover the review period plus the lead time. |
| 2026-11-28 | Warm start: day 0 opens with S computed from the first 7 days of sales. | The policy needs a starting stock; the first week of demand is the only data available on day 0. |
| 2026-11-28 | Sales are treated as demand; stock received at the start of its actual arrival date. | M5 has no stockout data, so observed sales stand in for demand. |
| 2026-11-28 | `simulate_inventory` first builds every series on every day from the global first to the global last sales date, with `units_sold = 0` for missing days. | The pure simulation rejects date gaps, and a quarantined sales row leaves one; a missing day counts as no demand. |
| 2026-11-28 | `simulate_inventory` writes nothing (returns 0) when both sim tables have rows and the last Delta commit of `sim_inventory_daily` is not older than `max(_updated_ts)` of `silver.sales_daily`. A change to the simulation code alone does not re-simulate: empty the two sim tables first. | A re-run of the job must add no Delta version; the full overwrite is the only write of these tables. |
| 2026-11-28 | `dq_checks` runs last with `run_if: ALL_DONE`. It reads the `ops.dq_results` rows of its own `run_id`, the latest as-of day of `gold.fact_stockout_risk` and its row count, and the series count of silver sales; `quality.evaluate_run` turns them into messages and the task raises one `RuntimeError` joining them. The expected sales day is `--as-of-date` (the job passes its `as_of_date` parameter) or, when empty, `max(sales_date)`. | A failed rule, stale gold or a wrong row count must fail the run, even when an earlier task failed; a re-run with no new rows records no rules and checks only the gold counts. |

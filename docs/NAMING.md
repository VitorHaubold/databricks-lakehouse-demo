# Naming conventions

Fully qualified example: `prod_supply_chain.stockout_radar_gold.fact_stockout_risk`
(catalog = environment + domain, schema = project + layer, table = model).

## Unity Catalog

| Object | Pattern | Example | Why |
|---|---|---|---|
| Environment | `dev`, `staging`, `prod` | `staging` | Databricks' own vocabulary. Staging is the prod-like test environment, deployed only by CI |
| Catalog | `<env>_<domain>` | `prod_supply_chain` | Environment first, so sorted lists group by environment. Named for the business domain, so several repos can share it |
| Schema | `<project>_<layer>` | `stockout_radar_silver` | Each repo owns a schema prefix; grants can stop at a layer |
| Layers | `landing`, `bronze`, `silver`, `gold`, `ops` | `stockout_radar_ops` | `landing` holds only volumes; `ops` holds pipeline bookkeeping |
| Volume | `<source_system>` inside the landing schema | `stockout_radar_landing.open_meteo` | Files grouped by the system they came from |
| Bronze table | `<source>_<entity>` | `m5_sell_prices` | Bronze mirrors the source |
| Silver table | `<entity>[_<grain>]`; `sim_` prefix if simulated | `sales_daily`, `sim_purchase_orders` | Source-agnostic; simulated data is impossible to miss |
| Gold table | `dim_<entity>`, `fact_<process>[_<grain>]` | `fact_stockout_risk` | Kimball conventions |
| Gold view | `vw_<subject>` | `vw_stockout_risk_latest` | The consumer contract: apps read views |
| Row filter / mask function | `rf_<subject>`, `cm_<subject>` | `rf_store_state` | Recognizable governance functions |

## Columns

- `snake_case` everywhere.
- `_id` natural key (`store_id`), `_key` surrogate or date key (`date_key`, INT yyyymmdd).
- `_date` for DATE, `_ts` for TIMESTAMP, `is_` / `has_` for BOOLEAN.
- Units as a suffix: `_units`, `_c`, `_mm`, `_7d` for a 7-day window.
- Technical columns start with an underscore: `_ingest_ts`, `_source_file`, `_rescued_data`, `_updated_ts`.
- Simulated rows carry `data_source = 'SIMULATED'`.

## Jobs and code

| Object | Pattern | Example |
|---|---|---|
| Job | `<project>_<purpose>` | `stockout_radar_pipeline` |
| Task | `<layer>_<entity>` or a verb | `silver_sales_daily`, `ingest_weather`, `reconcile` |
| Gold SQL file | `NN_<table>.sql` (run order) | `sql/gold/08_fact_stockout_risk.sql` |

## Identities

| Object | Pattern | Example |
|---|---|---|
| Group | `<domain>_<role>` | `supply_chain_engineers`, `supply_chain_analysts` |
| Service principal | `sp_<project>_<env or purpose>` | `sp_stockout_radar_prod`, `sp_stockout_radar_app` |

Grants go to groups and service principals, never to individual users.

## AWS

- Resources: `stockout-radar-<thing>`, for example `stockout-radar-tfstate-<account_id>`, `stockout-radar-github-actions`.
- Tags on everything: `Project=stockout-radar`, `ManagedBy=terraform`, `Repo=<owner>/stockout-radar`.

## Terraform state keys

`aws/main.tfstate`, `databricks/platform.tfstate`, `databricks/project/<env>.tfstate`.

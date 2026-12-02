# Naming conventions

Fully qualified example: `prod_supply_chain.stockout_risk.fact_stockout_risk`
(catalog = environment + domain, schema = layer or datamart, table = model).

The layout is Kimball's bus architecture on a medallion lakehouse: every source system shares the
integration layers (`landing`, `bronze`, `silver`), conformed dimensions are built once in
`conformed`, and each datamart has its own gold schema.

> The pre-M10 schemas `stockout_radar_<layer>` are no longer managed by Terraform and are dropped
> once ([DECISIONS #65](DECISIONS.md), RUNBOOK "Drop the pre-M10 schemas").

## Unity Catalog

| Object | Pattern | Example | Why |
|---|---|---|---|
| Environment | `dev`, `staging`, `prod` | `staging` | Databricks' own vocabulary. Staging is the prod-like test environment, deployed only by CI |
| Catalog | `<env>_<domain>` | `prod_supply_chain` | Environment first, so sorted lists group by environment. Named for the business domain, so several repos can share it |
| Integration schema | `landing`, `bronze`, `silver`, `ops` | `silver` | Shared by every source system; `landing` holds only volumes; `ops` holds pipeline bookkeeping |
| Conformed schema | `conformed` | `conformed.dim_store` | Dimensions built once and shared by every datamart |
| Gold schema | `gold` | `gold.fact_fuel_price` | Facts and aggregates of every job in `jobs/`, for consumers; analysts read it in prod, the app does not |
| Datamart schema | `<mart>`, the gold layer of one datamart | `stockout_risk` | Grants can stop at a datamart; the catalog already names the domain |
| Volume | `<source_system>` inside the landing schema | `landing.open_meteo` | Files grouped by the system they came from |
| Secret scope | `<domain>_<env>` | `supply_chain_prod` | One per domain and environment, like the catalogs; readable by the identity its jobs run as |
| Secret key | `<source_system>_<name>` | `fred_api_key` | The scope already names the environment |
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
| Job folder | `jobs/<name>/` (`^[a-z][a-z0-9_]*$`): steps `NN_<what>.ipynb` or `.sql`, and `settings.yml`; the job key is the folder name; `landing.<name>` is its landing volume when `landing_volume: true` | `jobs/fuel_prices/`, `jobs/m5/` |
| Job step | `NN_<what>.ipynb` or `NN_<what>.sql`, run in number order; the task key is `<what>` | `03_silver.ipynb` (task `silver`), `10_tags.sql` |
| Generated job file | `resources/jobs/<name>.job.yml`, written by `stockout-generate` or Run all in `jobs/_generate`, in the jobs repo; never edited by hand | `resources/jobs/m5.job.yml` |
| Orchestrator job | `<project>_pipeline`, in `resources/`; runs every job in `run_after` order, then `dq_checks` | `stockout_radar_pipeline` |
| Context job | `<project>_context`, in `resources/`; one wheel task, `context_graph`, run by the staging deploy after the pipeline; no schedule | `stockout_radar_context` |
| Context graph tables | `ops.context_nodes`, `ops.context_edges`, `ops.context_rules`: the job graph and the job rules, rewritten by the task `context_graph` | `staging_supply_chain.ops.context_nodes` |
| Run log task name | the name a step passes to `log_run` | `silver_weather_daily`, `simulate_inventory` |
| Python package | `lakehouse/<module>` (the platform only) | `lakehouse/quality` |

## Identities

| Object | Pattern | Example |
|---|---|---|
| Group | `<domain>_<role>` | `supply_chain_engineers`, `supply_chain_analysts` |
| Service principal | `sp_<project>_<env or purpose>` | `sp_stockout_radar_prod`, `sp_stockout_radar_app` |

Grants go to groups and service principals, never to individual users. The service principals keep their `sp_stockout_radar_*` names: Free Edition cannot rename them ([DECISIONS #60](DECISIONS.md), [LIMITATIONS_LOG](LIMITATIONS_LOG.md)).

## AWS

- Resources: `stockout-radar-<thing>`, for example `stockout-radar-tfstate-<account_id>`, `stockout-radar-github-actions`.
- Tags on everything: `Project=stockout-radar`, `ManagedBy=terraform`, `Repo=<owner>/databricks-lakehouse-demo`.

## Terraform state keys

`aws/main.tfstate`, `databricks/platform.tfstate`, `databricks/project/<env>.tfstate`.

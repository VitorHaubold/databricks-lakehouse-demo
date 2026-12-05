# Naming conventions

Fully qualified example: `prod_gold.stockout_risk.fact_stockout_risk`
(catalog = environment + layer, schema = a domain or one job, table = model).

The names come from two settings of the jobs repo's `platform.yml`: `domain` and `project`. The sample domain uses `sample_retail` and `sample_stockout` ([DECISIONS #100](DECISIONS.md)). `lakehouse.config` builds every catalog and namespace name; the Terraform stacks mirror it in their `locals`.

## Unity Catalog

Layer catalogs ([DECISIONS #99](DECISIONS.md)); `<env>` is `dev`, `staging` or `prod`.

| Object | Pattern | Example | Why |
|---|---|---|---|
| Catalog | `<env>_<layer>`, layer = `bronze`, `silver`, `gold`, `ops` | `prod_silver` | The layer is the audience boundary. The environment stays in the name because a metastore is shared by every workspace of a region |
| Bronze schema | `<source job>` | `dev_bronze.pos_feed` | One schema per source job, owned by it |
| Landing volume | `landing`, inside the source job's bronze schema | `/Volumes/dev_bronze/pos_feed/landing` | Files as they arrive |
| Silver schema | `<domain>` | `prod_silver.sample_retail` | One per domain; every job of the domain may use it |
| Conformed schema | `<domain>`, in the gold catalog | `prod_gold.sample_retail` | Dimensions built once, shared by every mart |
| Mart schema | `<mart job>`, in the gold catalog | `prod_gold.stockout_risk` | A mart owns its schema |
| Ops schema | `<domain>`, in the ops catalog | `prod_ops.sample_retail` | Runs, watermarks, quarantine, quality results, context graph |
| Checkpoints volume | `checkpoints`, in the ops schema | `/Volumes/prod_ops/sample_retail/checkpoints` | Stream state |
| Secret scope | `<domain>_<env>` | `sample_retail_prod` | One per domain and environment |
| Secret key | `<source_system>_<name>` | `pos_api_key` | The scope already names the environment |
| Bronze table | `<source>_<entity>` | `pos_sales` | Bronze mirrors the source |
| Silver table | `<entity>[_<grain>]`; `sim_` prefix if simulated | `sales_daily` | Source-agnostic; simulated data is impossible to miss |
| Gold table | `dim_<entity>`, `fact_<process>[_<grain>]` | `fact_stockout_risk` | Kimball conventions |
| Gold view | `vw_<subject>` | `vw_stockout_risk_latest` | The consumer contract: apps and viewers read views |

Table ids in `run_after`, the graph and the MCP tools are parameter-qualified: `silver.<t>`, `conformed.<t>`, `ops.<t>`, `bronze.<job>.<t>`, `gold.<job>.<t>`. A job names every table through its namespace parameter (`f"{silver}.items"`), never a literal catalog ([DESIGN.md](DESIGN.md), section 4).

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
| Job folder | `jobs/<name>/` (`^[a-z][a-z0-9_]*$`): steps and `settings.yml` with `kind`; the job key is the folder name | `jobs/pos_feed/` |
| Job step | `NN_<what>.ipynb` or `NN_<what>.sql`, run in number order; the task key is `<what>` | `03_silver.ipynb` (task `silver`) |
| Generated job file | `resources/jobs/<name>.job.yml`, written by `lakehouse-generate`, in the jobs repo; never edited by hand | `resources/jobs/pos_feed.job.yml` |
| Orchestrator job | `<project>_pipeline` | `sample_stockout_pipeline` |
| Context job | `<project>_context`: one task, `context_graph`, run by the staging deploy | `sample_stockout_context` |
| Context graph tables | `ops.context_nodes`, `context_edges`, `context_rules`, in the ops schema | `staging_ops.sample_retail.context_nodes` |
| Run log task name | the name a step passes to `log_run` | `silver_sales_daily` |
| Generated dev setup | `resources/dev_house.sql` (dev schemas and volumes, `IF NOT EXISTS`) | |
| Python package | `lakehouse/<module>` (the platform only) | `lakehouse/quality` |

## Identities

| Object | Pattern | Example |
|---|---|---|
| Group | `<domain>_<role>`; role = `engineers`, `analysts`, `viewers` | `sample_retail_engineers` |
| Service principal | `sp_<project>_<staging, prod or app>` | `sp_sample_stockout_prod` |

Grants go to groups and service principals, never to one user. A service principal can't be renamed on Free Edition ([LIMITATIONS_LOG](LIMITATIONS_LOG.md)): a new name means a new principal and new secrets.

## AWS

- Resources: `lakehouse-platform-<thing>`, for example `lakehouse-platform-tfstate-<account id>`.
- Tags on everything: `Project=lakehouse-platform`, `ManagedBy=terraform`, `Repo=<owner>/<platform repo>`.

## Terraform state keys

`aws/main.tfstate`, `databricks/shared.tfstate`, `databricks/domains/<domain>.tfstate`. The bootstrap state is local.

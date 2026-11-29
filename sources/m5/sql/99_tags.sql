USE IDENTIFIER(:catalog || '.bronze');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE bronze.m5_sales_wide SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE bronze.m5_sales_feed SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE bronze.m5_calendar SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE bronze.m5_sell_prices SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE silver.sales_daily SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE silver.item_prices_weekly SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE silver.calendar_days SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE silver.items SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE silver.stores SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE ops.quarantine SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE ops.dq_results SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE ops.reconciliation SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE ops.pipeline_runs SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');

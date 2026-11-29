USE IDENTIFIER(:catalog || '.stockout_radar_bronze');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE stockout_radar_bronze.m5_sales_wide SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_sales_feed SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_calendar SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_sell_prices SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.sales_daily SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.item_prices_weekly SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.calendar_days SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.items SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.stores SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.quarantine SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.dq_results SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.reconciliation SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.pipeline_runs SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');

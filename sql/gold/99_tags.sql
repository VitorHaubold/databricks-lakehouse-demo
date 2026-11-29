USE IDENTIFIER(:catalog || '.stockout_radar_gold');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE stockout_radar_bronze.m5_sales_wide SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_sales_feed SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_calendar SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.m5_sell_prices SET TAGS ('layer' = 'bronze', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_bronze.open_meteo_daily SET TAGS ('layer' = 'bronze', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.sales_daily SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.item_prices_weekly SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.calendar_days SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.items SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.stores SET TAGS ('layer' = 'silver', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.weather_daily SET TAGS ('layer' = 'silver', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.sim_inventory_daily SET TAGS ('layer' = 'silver', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_silver.sim_purchase_orders SET TAGS ('layer' = 'silver', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.dim_date SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.dim_store SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.dim_item SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.fact_sales_daily SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.fact_weather_daily SET TAGS ('layer' = 'gold', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.fact_inventory_daily SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_stockout_risk SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_stockout_risk_store SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_demand_forecast SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.ingest_watermarks SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.quarantine SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.dq_results SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.reconciliation SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.pipeline_runs SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');
ALTER VIEW stockout_radar_gold.vw_stockout_risk_latest SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');

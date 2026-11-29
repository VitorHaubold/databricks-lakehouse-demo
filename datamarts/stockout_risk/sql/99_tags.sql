USE IDENTIFIER(:catalog || '.stockout_radar_gold');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE stockout_radar_silver.sim_inventory_daily SET TAGS ('layer' = 'silver', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_silver.sim_purchase_orders SET TAGS ('layer' = 'silver', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_sales_daily SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.fact_weather_daily SET TAGS ('layer' = 'gold', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.fact_inventory_daily SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_stockout_risk SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_stockout_risk_store SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');
ALTER TABLE stockout_radar_gold.fact_demand_forecast SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER VIEW stockout_radar_gold.vw_stockout_risk_latest SET TAGS ('layer' = 'gold', 'source' = 'simulation', 'simulated' = 'true');

USE IDENTIFIER(:catalog || '.stockout_radar_gold');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE stockout_radar_gold.dim_date SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.dim_store SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');
ALTER TABLE stockout_radar_gold.dim_item SET TAGS ('layer' = 'gold', 'source' = 'm5', 'simulated' = 'false');

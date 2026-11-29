USE IDENTIFIER(:catalog || '.stockout_radar_bronze');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE stockout_radar_bronze.open_meteo_daily SET TAGS ('layer' = 'bronze', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_silver.weather_daily SET TAGS ('layer' = 'silver', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE stockout_radar_ops.ingest_watermarks SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');

USE IDENTIFIER(:catalog || '.bronze');

-- Databricks only: SET TAGS is Unity Catalog, local Spark can't run it.

ALTER TABLE bronze.open_meteo_daily SET TAGS ('layer' = 'bronze', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE silver.weather_daily SET TAGS ('layer' = 'silver', 'source' = 'open_meteo', 'simulated' = 'false');
ALTER TABLE ops.ingest_watermarks SET TAGS ('layer' = 'ops', 'source' = 'pipeline', 'simulated' = 'false');

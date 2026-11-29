USE IDENTIFIER(:catalog || '.stockout_radar_gold');

COMMENT ON TABLE stockout_radar_bronze.m5_sales_wide IS 'Legacy M5 backfill as landed: one row per store and item with one string column per day, d_1184 to d_1885 (702 daily unit columns, d_1184 is 2014-04-26). The day columns are not commented one by one';

ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `id` COMMENT 'M5 series id, item_store_evaluation';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `item_id` COMMENT 'M5 item id, for example FOODS_3_090';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `dept_id` COMMENT 'M5 department id';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `cat_id` COMMENT 'M5 category id';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `store_id` COMMENT 'M5 store id, for example CA_1';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `state_id` COMMENT 'State of the store (CA, TX or WI)';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `_ingest_ts` COMMENT 'When Auto Loader read the file row into bronze';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `_source_file` COMMENT 'Full path of the landing file the row came from';
ALTER TABLE stockout_radar_bronze.m5_sales_wide ALTER COLUMN `_rescued_data` COMMENT 'JSON of values Auto Loader could not fit the schema, NULL when none';

COMMENT ON TABLE stockout_radar_bronze.m5_sales_feed IS 'Weekly sales feed as landed: units per store, item and day, 7 days per week folder, all values as strings';

ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `store_id` COMMENT 'M5 store id';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `item_id` COMMENT 'M5 item id';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `date` COMMENT 'Sales day as text, yyyy-MM-dd';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `units` COMMENT 'Units sold that day as text';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `week` COMMENT 'Landing folder week=n the file came from, as text';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `_ingest_ts` COMMENT 'When Auto Loader read the file row into bronze';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `_source_file` COMMENT 'Full path of the landing file the row came from';
ALTER TABLE stockout_radar_bronze.m5_sales_feed ALTER COLUMN `_rescued_data` COMMENT 'JSON of values Auto Loader could not fit the schema, NULL when none';

COMMENT ON TABLE stockout_radar_bronze.m5_calendar IS 'M5 calendar as landed: one row per day with Walmart week, events and SNAP flags, all values as strings';

ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `date` COMMENT 'Calendar day as text, yyyy-MM-dd';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `wm_yr_wk` COMMENT 'Walmart week id as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `weekday` COMMENT 'Weekday name';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `wday` COMMENT 'Weekday number as text, 1 is Saturday';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `month` COMMENT 'Month number as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `year` COMMENT 'Year as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `d` COMMENT 'M5 day code, for example d_1913';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `event_name_1` COMMENT 'First event of the day, if any';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `event_type_1` COMMENT 'Type of the first event';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `event_name_2` COMMENT 'Second event of the day, if any';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `event_type_2` COMMENT 'Type of the second event';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `snap_CA` COMMENT '1 when SNAP purchases are allowed in California, as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `snap_TX` COMMENT '1 when SNAP purchases are allowed in Texas, as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `snap_WI` COMMENT '1 when SNAP purchases are allowed in Wisconsin, as text';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `_ingest_ts` COMMENT 'When Auto Loader read the file row into bronze';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `_source_file` COMMENT 'Full path of the landing file the row came from';
ALTER TABLE stockout_radar_bronze.m5_calendar ALTER COLUMN `_rescued_data` COMMENT 'JSON of values Auto Loader could not fit the schema, NULL when none';

COMMENT ON TABLE stockout_radar_bronze.m5_sell_prices IS 'M5 weekly sell prices as landed: one row per store, item and Walmart week, all values as strings';

ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `store_id` COMMENT 'M5 store id';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `item_id` COMMENT 'M5 item id';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `wm_yr_wk` COMMENT 'Walmart week id as text';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `sell_price` COMMENT 'Sell price in US dollars as text';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `_ingest_ts` COMMENT 'When Auto Loader read the file row into bronze';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `_source_file` COMMENT 'Full path of the landing file the row came from';
ALTER TABLE stockout_radar_bronze.m5_sell_prices ALTER COLUMN `_rescued_data` COMMENT 'JSON of values Auto Loader could not fit the schema, NULL when none';

COMMENT ON TABLE stockout_radar_bronze.open_meteo_daily IS 'Open-Meteo archive API responses as landed: one row per file, with the daily values as arrays';

ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `latitude` COMMENT 'Latitude of the weather location';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `longitude` COMMENT 'Longitude of the weather location';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `timezone` COMMENT 'Time zone of the weather location';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `daily` COMMENT 'Struct of arrays: time, temperature_2m_max, temperature_2m_min and precipitation_sum, one entry per day';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `location_id` COMMENT 'Weather location id, taken from the landing folder name';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `_ingest_ts` COMMENT 'When Auto Loader read the file row into bronze';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `_source_file` COMMENT 'Full path of the landing file the row came from';
ALTER TABLE stockout_radar_bronze.open_meteo_daily ALTER COLUMN `_rescued_data` COMMENT 'JSON of values Auto Loader could not fit the schema, NULL when none';

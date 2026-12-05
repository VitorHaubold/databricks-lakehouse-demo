CREATE TABLE IF NOT EXISTS IDENTIFIER(:silver || '.dim_item') (
  item_id STRING,
  dept_id STRING,
  category_id STRING
) USING DELTA;

USE IDENTIFIER(:catalog || '.conformed');

CREATE TABLE IF NOT EXISTS dim_item (
  item_id STRING,
  dept_id STRING,
  category_id STRING
) USING DELTA;

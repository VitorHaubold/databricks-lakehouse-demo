USE IDENTIFIER(:gold);

CREATE TABLE IF NOT EXISTS fact_items (
  item_id STRING,
  dept_id STRING,
  units INT
) USING DELTA;

INSERT OVERWRITE fact_items
SELECT item_id, dept_id, 1 FROM IDENTIFIER(:silver || '.dim_item');

CREATE OR REPLACE VIEW vw_items AS
SELECT item_id, dept_id, units FROM fact_items;

USE IDENTIFIER(:catalog || '.gold');

CREATE TABLE IF NOT EXISTS fact_items (
  item_id STRING,
  units INT
) USING DELTA;

CREATE OR REPLACE VIEW vw_items AS
SELECT d.item_id, d.dept_id, f.units
FROM IDENTIFIER(:catalog || '.conformed.dim_item') d
JOIN fact_items f ON f.item_id = d.item_id;

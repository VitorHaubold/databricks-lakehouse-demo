# Managed volumes: Free Edition has no external locations to point at.
resource "databricks_volume" "m5" {
  catalog_name = local.catalog
  schema_name  = databricks_schema.layer["landing"].name
  name         = "m5"
  volume_type  = "MANAGED"
  comment      = "M5 files as uploaded: wide backfill, weekly feed, calendar and prices"
}

resource "databricks_volume" "open_meteo" {
  catalog_name = local.catalog
  schema_name  = databricks_schema.layer["landing"].name
  name         = "open_meteo"
  volume_type  = "MANAGED"
  comment      = "Open-Meteo API responses as landed JSON"
}

resource "databricks_volume" "checkpoints" {
  catalog_name = local.catalog
  schema_name  = databricks_schema.layer["ops"].name
  name         = "checkpoints"
  volume_type  = "MANAGED"
  comment      = "Auto Loader schema and checkpoint locations"
}

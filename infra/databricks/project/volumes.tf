# Managed volumes: Free Edition has no external locations to point at.
locals {
  volumes = {
    m5          = { schema = "landing", comment = "M5 files as uploaded: wide backfill, weekly feed, calendar and prices" }
    open_meteo  = { schema = "landing", comment = "Open-Meteo API responses as landed JSON" }
    checkpoints = { schema = "ops", comment = "Auto Loader schema and checkpoint locations" }
  }
}

resource "databricks_volume" "this" {
  for_each = local.volumes

  catalog_name = local.catalog
  schema_name  = databricks_schema.this[each.value.schema].name
  name         = each.key
  volume_type  = "MANAGED"
  comment      = each.value.comment
}

# Legacy: the pre-M10 volumes in stockout_radar_landing and stockout_radar_ops (DECISIONS #60).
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

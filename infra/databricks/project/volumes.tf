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

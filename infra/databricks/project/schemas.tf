locals {
  layer_comments = {
    landing = "Raw files as received (volumes only)"
    bronze  = "Append-only copies of the landed files"
    silver  = "Cleaned, typed, one row per business key"
    gold    = "Kimball star schema and consumer views"
    ops     = "Pipeline bookkeeping: watermarks, quarantine, quality results, reconciliation, runs"
  }
}

resource "databricks_schema" "layer" {
  for_each = toset(local.layers)

  catalog_name = local.catalog
  name         = "stockout_radar_${each.key}"
  comment      = local.layer_comments[each.key]
  properties = {
    project = "stockout_radar"
    layer   = each.key
  }
}

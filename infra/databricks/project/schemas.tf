locals {
  # Kimball bus on a medallion lakehouse (DECISIONS #60): shared integration layers per source
  # system, one schema of conformed dimensions, and one gold schema per datamart.
  schemas = {
    landing       = { layer = "landing", comment = "Raw files as received, one volume per source system" }
    bronze        = { layer = "bronze", comment = "Append-only copies of the landed files" }
    silver        = { layer = "silver", comment = "Cleaned, typed, one row per business key" }
    conformed     = { layer = "gold", comment = "Conformed dimensions shared by every datamart" }
    stockout_risk = { layer = "gold", comment = "Stockout risk datamart: facts and the views consumers read" }
    ops           = { layer = "ops", comment = "Pipeline bookkeeping: watermarks, quarantine, quality results, reconciliation, runs" }
  }

  legacy_comments = {
    landing = "Raw files as received (volumes only)"
    bronze  = "Append-only copies of the landed files"
    silver  = "Cleaned, typed, one row per business key"
    gold    = "Kimball star schema and consumer views"
    ops     = "Pipeline bookkeeping: watermarks, quarantine, quality results, reconciliation, runs"
  }
}

resource "databricks_schema" "this" {
  for_each = local.schemas

  catalog_name = local.catalog
  name         = each.key
  comment      = each.value.comment
  properties = {
    layer = each.value.layer
  }
}

# Legacy: the pre-M10 schemas, still read by the job on main until the restructure is released.
resource "databricks_schema" "layer" {
  for_each = toset(local.legacy_layers)

  catalog_name = local.catalog
  name         = "stockout_radar_${each.key}"
  comment      = local.legacy_comments[each.key]
  properties = {
    project = "stockout_radar"
    layer   = each.key
  }
}

locals {
  repo_root = "${path.module}/../../.."

  # Kimball bus on a medallion lakehouse (DECISIONS #60): shared integration layers per source
  # system and one schema of conformed dimensions.
  base_schemas = {
    landing   = { layer = "landing", comment = "Raw files as received, one volume per source system" }
    bronze    = { layer = "bronze", comment = "Append-only copies of the landed files" }
    silver    = { layer = "silver", comment = "Cleaned, typed, one row per business key" }
    conformed = { layer = "gold", comment = "Conformed dimensions shared by every datamart" }
    gold      = { layer = "gold", comment = "Gold tables of every job: facts and aggregates for consumers" }
    ops       = { layer = "ops", comment = "Pipeline bookkeeping: watermarks, quarantine, quality results, reconciliation, runs" }
  }

  # One gold schema per datamart (the jobs of a mart write into it). The marts are listed in the
  # jobs repo's platform.yml; scripts/plan_guard.py reads the same list (DECISIONS #82, #93).
  marts = yamldecode(file("${local.jobs_root}/platform.yml")).marts
  mart_schemas = {
    for name in local.marts : name => {
      layer   = "gold"
      comment = "${upper(substr(name, 0, 1))}${replace(substr(name, 1, -1), "_", " ")} datamart: facts and the views consumers read"
    }
  }
  schemas = merge(local.base_schemas, local.mart_schemas)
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

# Schema grants (DESIGN section 5). In dev the platform stack gives engineers ALL_PRIVILEGES on the
# catalog, so nothing is granted here.
data "databricks_service_principal" "env" {
  count        = local.is_dev ? 0 : 1
  display_name = "sp_stockout_radar_${var.env}"
}

data "databricks_service_principal" "app" {
  count        = var.env == "prod" ? 1 : 0
  display_name = "sp_stockout_radar_app"
}

locals {
  env_sp_id = local.is_dev ? null : data.databricks_service_principal.env[0].application_id
  app_sp_id = var.env == "prod" ? data.databricks_service_principal.app[0].application_id : null

  pipeline_privileges = [
    "USE_SCHEMA", "CREATE_TABLE", "CREATE_VOLUME", "CREATE_FUNCTION",
    "MODIFY", "SELECT", "READ_VOLUME", "WRITE_VOLUME",
  ]
  read_privileges = ["USE_SCHEMA", "SELECT"]

  pipeline_grant = [{ principal = local.env_sp_id, privileges = local.pipeline_privileges }]
  analysts_read  = var.env == "prod" ? [{ principal = "supply_chain_analysts", privileges = local.read_privileges }] : []
  app_read       = var.env == "prod" ? [{ principal = local.app_sp_id, privileges = local.read_privileges }] : []

  # Who else may use each schema. Views run with their owner's rights, so the app reads the
  # datamart's views without a grant on conformed.
  consumers = {
    landing = [{
      principal  = "supply_chain_engineers"
      privileges = ["USE_SCHEMA", "READ_VOLUME", "WRITE_VOLUME"]
    }]
    conformed     = local.analysts_read
    stockout_risk = concat(local.analysts_read, local.app_read)
    ops           = local.app_read
  }

  schema_grants = local.is_dev ? {} : {
    for name in keys(local.schemas) : name => concat(local.pipeline_grant, lookup(local.consumers, name, []))
  }

  # Legacy schemas keep their pre-M10 grants: gold had what stockout_risk has now.
  legacy_grants = local.is_dev ? {} : {
    for layer in local.legacy_layers : layer => concat(
      local.pipeline_grant,
      lookup(local.consumers, layer == "gold" ? "stockout_risk" : layer, []),
    )
  }
}

# databricks_grants is authoritative per schema: it removes any grant not listed here.
resource "databricks_grants" "this" {
  for_each = local.schema_grants

  schema = "${local.catalog}.${databricks_schema.this[each.key].name}"

  dynamic "grant" {
    for_each = each.value
    content {
      principal  = grant.value.principal
      privileges = grant.value.privileges
    }
  }
}

# Legacy (DECISIONS #60).
resource "databricks_grants" "schema" {
  for_each = local.legacy_grants

  schema = "${local.catalog}.${databricks_schema.layer[each.key].name}"

  dynamic "grant" {
    for_each = each.value
    content {
      principal  = grant.value.principal
      privileges = grant.value.privileges
    }
  }
}

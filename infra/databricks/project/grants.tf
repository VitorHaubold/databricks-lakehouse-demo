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

  # Grants per layer. An empty list means "no grants resource" for that schema.
  schema_grants = local.is_dev ? { for layer in local.layers : layer => [] } : {
    for layer in local.layers : layer => concat(
      [{ principal = local.env_sp_id, privileges = local.pipeline_privileges }],
      layer == "landing" ? [{
        principal  = "supply_chain_engineers"
        privileges = ["USE_SCHEMA", "READ_VOLUME", "WRITE_VOLUME"]
      }] : [],
      var.env == "prod" && layer == "gold" ? [
        { principal = "supply_chain_analysts", privileges = local.read_privileges },
        { principal = local.app_sp_id, privileges = local.read_privileges },
      ] : [],
      var.env == "prod" && layer == "ops" ? [
        { principal = local.app_sp_id, privileges = local.read_privileges },
      ] : [],
    )
  }
}

# databricks_grants is authoritative per schema: it removes any grant not listed here.
resource "databricks_grants" "schema" {
  for_each = { for layer, grants in local.schema_grants : layer => grants if length(grants) > 0 }

  schema = "${local.catalog}.${databricks_schema.layer[each.key].name}"

  dynamic "grant" {
    for_each = each.value
    content {
      principal  = grant.value.principal
      privileges = grant.value.privileges
    }
  }
}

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

  # The context App (staging only) reads the schemas its tools describe and writes its call log,
  # `ops.context_calls`, so it gets MODIFY on ops. Table-level grants are not used here: the table
  # is created by the pipeline's first run, after this stack is applied, and a grant on a table
  # that does not exist yet fails the apply. Its code only ever INSERTs into that one table.
  context_app_sp = local.has_context_app ? databricks_app.context[0].service_principal_client_id : null
  context_read   = local.has_context_app ? [{ principal = local.context_app_sp, privileges = local.read_privileges }] : []
  context_ops    = local.has_context_app ? [{ principal = local.context_app_sp, privileges = concat(local.read_privileges, ["MODIFY"]) }] : []

  # The app reads these marts. Exposing a new mart to the app is a deliberate change: add its name
  # here (every mart is readable by the analysts without a line).
  app_marts = ["stockout_risk"]

  # Who else may use each schema. Views run with their owner's rights, so the app reads the
  # datamart's views without a grant on conformed.
  consumers = merge(
    {
      landing = [{
        principal  = "supply_chain_engineers"
        privileges = ["USE_SCHEMA", "READ_VOLUME", "WRITE_VOLUME"]
      }]
      bronze    = local.context_read
      silver    = local.context_read
      conformed = concat(local.analysts_read, local.context_read)
      gold      = concat(local.analysts_read, local.context_read)
      ops       = concat(local.app_read, local.context_ops)
    },
    {
      for name in keys(local.mart_schemas) :
      name => concat(local.analysts_read, contains(local.app_marts, name) ? local.app_read : [], local.context_read)
    },
  )

  schema_grants = local.is_dev ? {} : {
    for name in keys(local.schemas) : name => concat(local.pipeline_grant, lookup(local.consumers, name, []))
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

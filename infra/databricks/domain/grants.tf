# Identity grants only, each a databricks_grant: authoritative for one principal on one securable,
# so the grants of other domains and of people (given in the UI) are left alone. Never a group here.
locals {
  # Each robot may use its environment's four catalogs and create schemas there; the bundle it
  # deploys creates the schemas and volumes, which it then owns.
  robot_grants = {
    for pair in setproduct(local.robots, local.layers) :
    "${pair[0]}_${pair[1]}" => { robot = pair[0], catalog = "${pair[0]}_${pair[1]}" }
  }

  # The app reads prod only: the marts it serves (gold.<mart>) and the domain's ops schema.
  # The schemas come from the prod bundle deploy, so they must exist before this apply.
  app_schemas = local.has_app ? concat(
    [for mart in local.app_marts : "prod_gold.${mart}"],
    ["prod_ops.${local.domain}"],
  ) : []
}

resource "databricks_grant" "robot_catalog" {
  for_each = local.robot_grants

  catalog    = each.value.catalog
  principal  = databricks_service_principal.robot[each.value.robot].application_id
  privileges = ["USE_CATALOG", "CREATE_SCHEMA"]
}

resource "databricks_grant" "app_catalog" {
  for_each = local.has_app ? toset(["prod_gold", "prod_ops"]) : toset([])

  catalog    = each.key
  principal  = databricks_service_principal.app[0].application_id
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "app_schema" {
  for_each = toset(local.app_schemas)

  schema     = each.key
  principal  = databricks_service_principal.app[0].application_id
  privileges = ["USE_SCHEMA", "SELECT"]
}

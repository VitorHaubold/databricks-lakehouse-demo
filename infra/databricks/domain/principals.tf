# The domain's service principals: one robot per deploy environment (its jobs run as it) and the
# app's, only when platform.yml declares `app`. Their OAuth secrets are made by `make sp-secrets`,
# never here.
resource "databricks_service_principal" "robot" {
  for_each = toset(local.robots)

  display_name          = "sp_${local.project}_${each.key}"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_service_principal" "app" {
  count = local.has_app ? 1 : 0

  display_name          = "sp_${local.project}_app"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_group" "engineers" {
  display_name = "supply_chain_engineers"
}

resource "databricks_group" "analysts" {
  display_name = "supply_chain_analysts"
}

data "databricks_current_user" "me" {}

resource "databricks_group_member" "me_engineer" {
  group_id  = databricks_group.engineers.id
  member_id = data.databricks_current_user.me.id
}

resource "databricks_service_principal" "staging" {
  display_name          = "sp_stockout_radar_staging"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_service_principal" "prod" {
  display_name          = "sp_stockout_radar_prod"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_service_principal" "app" {
  display_name          = "sp_stockout_radar_app"
  workspace_access      = true
  databricks_sql_access = true
}

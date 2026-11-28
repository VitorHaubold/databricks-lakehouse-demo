# Groups are account groups, created by hand in the workspace UI (Settings > Identity and access >
# Groups > Add group), with members added there too. Unity Catalog grants accept only account
# groups, and on Free Edition Terraform can only create workspace-local ones (LIMITATIONS_LOG).
# Everything below refers to the groups by name.
locals {
  engineers_group = "supply_chain_engineers"
  analysts_group  = "supply_chain_analysts"
}

# The first apply created workspace-local groups and a membership; they are deleted in the UI and
# only dropped from state here (no API call).
removed {
  from = databricks_group.engineers
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_group.analysts
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_group_member.me_engineer
  lifecycle {
    destroy = false
  }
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

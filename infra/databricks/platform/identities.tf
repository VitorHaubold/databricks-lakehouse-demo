# Groups are account groups, created by hand in the workspace UI (Settings > Identity and access >
# Groups > Add group), with members added there too. Unity Catalog grants accept only account
# groups, and on Free Edition Terraform can only create workspace-local ones (LIMITATIONS_LOG).
# Everything below refers to the groups by name.
locals {
  engineers_group = "${var.domain}_engineers"
  analysts_group  = "${var.domain}_analysts"
  # "supply_chain" becomes "Supply chain" in comments.
  domain_title = "${upper(substr(var.domain, 0, 1))}${replace(substr(var.domain, 1, -1), "_", " ")}"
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
  display_name          = "sp_${var.project}_staging"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_service_principal" "prod" {
  display_name          = "sp_${var.project}_prod"
  workspace_access      = true
  databricks_sql_access = true
}

resource "databricks_service_principal" "app" {
  display_name          = "sp_${var.project}_app"
  workspace_access      = true
  databricks_sql_access = true
}

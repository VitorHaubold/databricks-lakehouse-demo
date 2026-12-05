provider "databricks" {
  alias      = "account"
  host       = "https://accounts.cloud.databricks.com"
  account_id = var.account_id
}

provider "databricks" {
  alias = "prod_workspace"
  host  = var.workspace_urls["prod"]
}

# One metastore per region, shared by the three workspaces.
resource "databricks_metastore" "primary" {
  provider      = databricks.account
  name          = "primary"
  region        = var.region
  force_destroy = false
}

resource "databricks_metastore_assignment" "env" {
  provider     = databricks.account
  for_each     = var.workspace_ids
  metastore_id = databricks_metastore.primary.id
  workspace_id = each.value
}

# Each <env>_<layer> catalog is visible only in its own environment's workspace. This needs
# isolation_mode = "ISOLATED" on the catalogs, which the shared stack would set in a real company.
locals {
  catalog_workspaces = {
    for pair in setproduct(keys(var.workspace_ids), ["bronze", "silver", "gold", "ops"]) :
    "${pair[0]}_${pair[1]}" => var.workspace_ids[pair[0]]
  }
}

resource "databricks_workspace_binding" "catalog" {
  provider       = databricks.prod_workspace
  for_each       = local.catalog_workspaces
  securable_name = each.key
  securable_type = "catalog"
  workspace_id   = each.value
}

# Jobs in prod may only use small, auto-terminating, tagged compute.
resource "databricks_cluster_policy" "jobs" {
  provider = databricks.prod_workspace
  name     = "${replace(var.platform_name, "_", "-")}-jobs"
  definition = jsonencode({
    autotermination_minutes = { type = "fixed", value = 20 }
    num_workers             = { type = "range", maxValue = 4 }
    "custom_tags.Project"   = { type = "fixed", value = replace(var.platform_name, "_", "-") }
    node_type_id            = { type = "allowlist", values = ["m5d.large", "m5d.xlarge"] }
  })
}

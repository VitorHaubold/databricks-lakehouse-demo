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

# Each <env>_<domain> catalog is visible only in its own workspace. This needs
# isolation_mode = "ISOLATED" on the catalogs, which the platform stack would set in a real company.
resource "databricks_workspace_binding" "catalog" {
  provider       = databricks.prod_workspace
  for_each       = var.workspace_ids
  securable_name = "${each.key}_${var.domain}"
  securable_type = "catalog"
  workspace_id   = each.value
}

# Jobs in prod may only use small, auto-terminating, tagged compute.
resource "databricks_cluster_policy" "jobs" {
  provider = databricks.prod_workspace
  name     = "${replace(var.project, "_", "-")}-jobs"
  definition = jsonencode({
    autotermination_minutes = { type = "fixed", value = 20 }
    num_workers             = { type = "range", maxValue = 4 }
    "custom_tags.Project"   = { type = "fixed", value = replace(var.project, "_", "-") }
    node_type_id            = { type = "allowlist", values = ["m5d.large", "m5d.xlarge"] }
  })
}

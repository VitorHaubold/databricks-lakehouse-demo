# One catalog per environment, in the workspace's default storage (Free Edition has no storage root).
resource "databricks_catalog" "env" {
  for_each = toset(["dev", "staging", "prod"])

  name    = "${each.key}_supply_chain"
  comment = "Supply chain domain, ${each.key} environment. Shared by several repos; managed by infra/databricks/platform."

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  engineer_read = ["USE_CATALOG", "USE_SCHEMA", "SELECT"]

  # Catalog-level grants per environment (DESIGN section 5). Principals are group display names
  # or service principal application IDs.
  catalog_grants = {
    dev = [
      { principal = databricks_group.engineers.display_name, privileges = ["ALL_PRIVILEGES"] },
    ]
    staging = [
      { principal = databricks_group.engineers.display_name, privileges = local.engineer_read },
      { principal = databricks_service_principal.staging.application_id, privileges = ["USE_CATALOG"] },
    ]
    prod = [
      { principal = databricks_group.engineers.display_name, privileges = local.engineer_read },
      { principal = databricks_service_principal.prod.application_id, privileges = ["USE_CATALOG"] },
      { principal = databricks_service_principal.app.application_id, privileges = ["USE_CATALOG"] },
      { principal = databricks_group.analysts.display_name, privileges = ["USE_CATALOG"] },
    ]
  }
}

# databricks_grants is authoritative per catalog: it removes any grant not listed here.
# The catalogs are shared with other repos, so their catalog-level grants are added to this list.
resource "databricks_grants" "catalog" {
  for_each = databricks_catalog.env

  catalog = each.value.name

  dynamic "grant" {
    for_each = local.catalog_grants[each.key]
    content {
      principal  = grant.value.principal
      privileges = grant.value.privileges
    }
  }
}

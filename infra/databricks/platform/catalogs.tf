# One catalog per environment, in the workspace's default storage (Free Edition has no storage root).
# Free Edition: the catalogs API refuses to create a catalog on Default Storage ("Metastore storage
# root URL does not exist"), but SQL can. `make catalogs` creates them with SQL once; these import
# blocks adopt them, and Terraform manages them (comment, grants, prevent_destroy) from then on.
import {
  for_each = toset(["dev", "staging", "prod"])
  to       = databricks_catalog.env[each.key]
  id       = "${each.key}_${var.domain}"
}

resource "databricks_catalog" "env" {
  for_each = toset(["dev", "staging", "prod"])

  name    = "${each.key}_${var.domain}"
  comment = "${local.domain_title} domain, ${each.key} environment. Shared by several repos; managed by infra/databricks/platform."

  lifecycle {
    prevent_destroy = true
    # Set by Databricks for SQL-created catalogs on Default Storage: storage_root is the metastore's
    # default location (a change would force a replace) and properties gains a "collation" key.
    ignore_changes = [storage_root, properties]
  }
}

locals {
  engineer_read = ["USE_CATALOG", "USE_SCHEMA", "SELECT"]

  # CI applies infra/databricks/project as the environment's service principal (deploy.yml,
  # release.yml), on schemas and volumes that Vitor created and owns. CREATE_SCHEMA lets it add a
  # schema; MANAGE on its own catalog lets it update and grant on those existing objects. Never on
  # another environment's catalog. The first platform apply proves the metastore accepts MANAGE.
  # The project stack's databricks_grants are on schemas, not on the catalog, so the SP's own MANAGE
  # (which would be stripped if it managed catalog grants itself) is not at risk; only this stack,
  # run by an admin, manages catalog grants.
  ci_apply = ["USE_CATALOG", "CREATE_SCHEMA", "MANAGE"]

  # Catalog-level grants per environment (DESIGN section 5). Principals are group display names
  # or service principal application IDs.
  catalog_grants = {
    dev = [
      { principal = local.engineers_group, privileges = ["ALL_PRIVILEGES"] },
    ]
    staging = [
      { principal = local.engineers_group, privileges = local.engineer_read },
      { principal = databricks_service_principal.staging.application_id, privileges = local.ci_apply },
    ]
    prod = [
      { principal = local.engineers_group, privileges = local.engineer_read },
      { principal = databricks_service_principal.prod.application_id, privileges = local.ci_apply },
      { principal = databricks_service_principal.app.application_id, privileges = ["USE_CATALOG"] },
      { principal = local.analysts_group, privileges = ["USE_CATALOG"] },
    ]
  }
}

# databricks_grants is authoritative per catalog: it removes any grant not listed here.
# The catalogs are shared with other repos, so their catalog-level grants are added to this list.
# The project stack's databricks_grant adds USE_CATALOG on staging for the context App's service
# principal (infra/databricks/project/context_app.tf, DECISIONS #90). It is not in the list above,
# so applying this stack would remove it: add that principal to catalog_grants.staging first.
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

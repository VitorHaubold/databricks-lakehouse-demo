# The twelve layer catalogs <env>_<layer>, shared by every domain, in the workspace's default
# storage (Free Edition has no storage root). Free Edition: the catalogs API refuses to create a
# catalog on Default Storage ("Metastore storage root URL does not exist"), but SQL can.
# `make catalogs` creates them with SQL once; these import blocks adopt them. Terraform builds the
# names here because it can't call lakehouse.config; both follow docs/NAMING.md.
locals {
  catalogs = {
    for pair in setproduct(local.envs, local.layers) :
    "${pair[0]}_${pair[1]}" => { env = pair[0], layer = pair[1] }
  }
}

import {
  for_each = local.catalogs
  to       = databricks_catalog.layer[each.key]
  id       = each.key
}

# No grants here: each domain stack grants its robots on these catalogs (databricks_grant, one
# principal each), and people get theirs in the UI (docs/GOVERNANCE.md).
resource "databricks_catalog" "layer" {
  for_each = local.catalogs

  name    = each.key
  comment = "${title(each.value.layer)} layer, ${each.value.env} environment. Shared by every domain; managed by infra/databricks/shared."

  lifecycle {
    prevent_destroy = true
    # Set by Databricks for SQL-created catalogs on Default Storage: storage_root is the metastore's
    # default location (a change would force a replace) and properties gains a "collation" key.
    ignore_changes = [storage_root, properties]
  }
}

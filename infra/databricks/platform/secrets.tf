# One secret scope per environment for the supply chain domain (DECISIONS #64, #68). Terraform creates
# the scopes and who may use them, never a secret value: a source's owner puts the key in from a
# workspace notebook (ADDING_A_SOURCE.md). Workspace admins (and the scope's creator) can always
# manage a scope.
resource "databricks_secret_scope" "env" {
  for_each = toset(["dev", "staging", "prod"])

  name = "supply_chain_${each.key}"
}

locals {
  # Dev jobs run as the engineer, who also puts in the dev keys of the sources they own. Staging and
  # prod are read by the service principal their jobs run as; only admins write their keys.
  scope_access = {
    dev     = { principal = local.engineers_group, permission = "WRITE" }
    staging = { principal = databricks_service_principal.staging.application_id, permission = "READ" }
    prod    = { principal = databricks_service_principal.prod.application_id, permission = "READ" }
  }
}

resource "databricks_secret_acl" "access" {
  for_each = local.scope_access

  scope      = databricks_secret_scope.env[each.key].name
  principal  = each.value.principal
  permission = each.value.permission
}

# Renamed from "read" when dev became WRITE (DECISIONS #68).
moved {
  from = databricks_secret_acl.read
  to   = databricks_secret_acl.access
}

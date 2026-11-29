# One secret scope per environment for the supply chain domain (DECISIONS #64). Terraform creates the
# scopes and who may read them, never a secret value: `make source-secrets` writes the values from
# .env. Workspace admins (and the scope's creator) can always manage a scope.
resource "databricks_secret_scope" "env" {
  for_each = toset(["dev", "staging", "prod"])

  name = "supply_chain_${each.key}"
}

locals {
  # Who may read each scope: the identity its jobs run as. Dev jobs run as the engineer.
  scope_readers = {
    dev     = local.engineers_group
    staging = databricks_service_principal.staging.application_id
    prod    = databricks_service_principal.prod.application_id
  }
}

resource "databricks_secret_acl" "read" {
  for_each = local.scope_readers

  scope      = databricks_secret_scope.env[each.key].name
  principal  = each.value
  permission = "READ"
}

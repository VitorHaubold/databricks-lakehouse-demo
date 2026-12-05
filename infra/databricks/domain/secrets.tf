# One secret scope per environment, <domain>_<env>. Terraform creates the scopes and who may read
# them, never a secret value: a source's owner puts the key in from a workspace notebook
# (ADDING_A_JOB.md). Workspace admins (and the scope's creator) can always manage a scope.
resource "databricks_secret_scope" "env" {
  for_each = toset(local.envs)

  name = "${local.domain}_${each.key}"
}

# Staging and prod jobs run as their robot, which reads its own scope. The dev scope has no ACL in
# code: engineers get WRITE with a CLI step (docs/GOVERNANCE.md), since a group stays out of here.
resource "databricks_secret_acl" "robot" {
  for_each = toset(local.robots)

  scope      = databricks_secret_scope.env[each.key].name
  principal  = databricks_service_principal.robot[each.key].application_id
  permission = "READ"
}

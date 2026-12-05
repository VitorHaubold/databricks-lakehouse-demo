# Application IDs identify the service principals; they are not secrets.
output "service_principal_application_ids" {
  description = "Application (client) IDs of the domain's service principals."
  value = merge(
    { for env, robot in databricks_service_principal.robot : env => robot.application_id },
    local.has_app ? { app = databricks_service_principal.app[0].application_id } : {},
  )
}

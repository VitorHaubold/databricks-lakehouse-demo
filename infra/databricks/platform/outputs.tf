# Application IDs identify the service principals; they are not secrets.
output "service_principal_application_ids" {
  description = "Application (client) IDs of the three service principals."
  value = {
    staging = databricks_service_principal.staging.application_id
    prod    = databricks_service_principal.prod.application_id
    app     = databricks_service_principal.app.application_id
  }
}

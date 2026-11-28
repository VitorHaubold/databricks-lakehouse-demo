# The Free Edition starter warehouse already exists. It is imported, not created, and its
# arguments mirror the current settings so that the import changes nothing.
import {
  to = databricks_sql_endpoint.starter
  id = var.warehouse_id
}

resource "databricks_sql_endpoint" "starter" {
  name                      = "Serverless Starter Warehouse"
  cluster_size              = "2X-Small"
  auto_stop_mins            = 10
  min_num_clusters          = 1
  max_num_clusters          = 1
  enable_serverless_compute = true
  enable_photon             = true
  warehouse_type            = "PRO"
  spot_instance_policy      = "COST_OPTIMIZED"

  lifecycle {
    prevent_destroy = true
  }
}

# Authoritative: this replaces the warehouse's default ACL. Workspace admins keep access.
resource "databricks_permissions" "warehouse" {
  sql_endpoint_id = databricks_sql_endpoint.starter.id

  access_control {
    group_name       = databricks_group.engineers.display_name
    permission_level = "CAN_MANAGE"
  }

  access_control {
    service_principal_name = databricks_service_principal.staging.application_id
    permission_level       = "CAN_USE"
  }

  access_control {
    service_principal_name = databricks_service_principal.prod.application_id
    permission_level       = "CAN_USE"
  }

  access_control {
    service_principal_name = databricks_service_principal.app.application_id
    permission_level       = "CAN_USE"
  }
}

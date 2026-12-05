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

locals {
  # Per domain: the staging and prod robots, and the app when platform.yml declares `app`.
  # The domain stacks create them, so this plan only works after each domain stack is applied.
  robot_names = merge([
    for domain, settings in local.domains : merge(
      { for env in ["staging", "prod"] : "${domain}_${env}" => "sp_${settings.project}_${env}" },
      can(settings.app) ? { "${domain}_app" = "sp_${settings.project}_app" } : {},
    )
  ]...)

  # warehouse_groups maps engineers, analysts or viewers to a level; the group is <domain>_<key>.
  # The groups are account groups made in the UI before the apply (docs/GOVERNANCE.md).
  warehouse_groups = merge([
    for domain, settings in local.domains : {
      for key, level in try(settings.warehouse_groups, {}) : "${domain}_${key}" => level
    }
  ]...)

  warehouse_principals = toset(concat(
    [for robot in data.databricks_service_principal.robot : robot.application_id],
    var.extra_warehouse_principals,
  ))
}

data "databricks_service_principal" "robot" {
  for_each = local.robot_names

  display_name = each.value
}

# Authoritative: this replaces the warehouse's access list. Workspace admins keep CAN_MANAGE.
resource "databricks_permissions" "warehouse" {
  sql_endpoint_id = databricks_sql_endpoint.starter.id

  dynamic "access_control" {
    for_each = local.warehouse_principals
    content {
      service_principal_name = access_control.value
      permission_level       = "CAN_USE"
    }
  }

  dynamic "access_control" {
    for_each = local.warehouse_groups
    content {
      group_name       = access_control.key
      permission_level = access_control.value
    }
  }
}

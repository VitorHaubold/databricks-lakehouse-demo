# The context MCP server as a Databricks App, staging only (DECISIONS #90). Terraform owns the App
# object, who may use it, what its service principal may read and the job that restarts it each
# night (a Free Edition App stops 24 hours after it starts). The App's code is deployed by the
# jobs repo's staging deploy with `databricks apps deploy`, after the bundle deploy.
locals {
  has_context_app  = var.env == "staging"
  context_app_name = "mcp-${replace(var.project, "_", "-")}-context"
  has_restart_job  = local.has_context_app && var.platform_version != ""

  # The release asset of lakehouse/generate/jobs.py (RELEASE_WHEEL), at the version the jobs repo pins.
  platform_wheel = "https://github.com/VitorHaubold/databricks-lakehouse-demo/releases/download/platform-v${var.platform_version}/lakehouse_platform-${var.platform_version}-py3-none-any.whl"
}

# The same warehouse the bundle looks up by name.
data "databricks_sql_warehouse" "starter" {
  count = local.has_context_app ? 1 : 0

  name = "Serverless Starter Warehouse"
}

# No user_api_scopes: the App queries as its own service principal, because a bearer caller's
# forwarded token is refused for the sql scope (probe P3).
resource "databricks_app" "context" {
  count = local.has_context_app ? 1 : 0

  name        = local.context_app_name
  description = "MCP server that gives coding agents the platform's rules and table graph (lakehouse-context)."

  # app.yaml reads the warehouse id from this resource (valueFrom: sql-warehouse), which the
  # jobs-deploy workflow writes.
  resources = [{
    name = "sql-warehouse"
    sql_warehouse = {
      id         = data.databricks_sql_warehouse.starter[0].id
      permission = "CAN_USE"
    }
  }]
}

# Authoritative: engineers may open the App; the service principal that CI applies this as keeps
# CAN_MANAGE, because it deploys the App's code. Workspace admins keep access.
resource "databricks_permissions" "context_app" {
  count = local.has_context_app ? 1 : 0

  app_name = databricks_app.context[0].name

  access_control {
    group_name       = "${var.domain}_engineers"
    permission_level = "CAN_USE"
  }

  access_control {
    service_principal_name = data.databricks_service_principal.env[0].application_id
    permission_level       = "CAN_MANAGE"
  }
}

# The schema grants of the App's service principal are in grants.tf (read the schemas the tools
# describe, MODIFY on ops for its call log). The catalog needs USE_CATALOG: a single grant, so it
# only adds this principal. The platform stack's catalog grants are authoritative and do not list
# it (see infra/databricks/platform/catalogs.tf).
resource "databricks_grant" "context_app_catalog" {
  count = local.has_context_app ? 1 : 0

  catalog    = local.catalog
  principal  = databricks_app.context[0].service_principal_client_id
  privileges = ["USE_CATALOG"]
}

# Stops and starts the App daily at 04:00 UTC. It runs as the service principal that applied this
# stack, which owns the App. Only created once the jobs repo passes platform_version.
resource "databricks_job" "context_app_restart" {
  count = local.has_restart_job ? 1 : 0

  name                = "${var.project}_context_app_restart"
  description         = "Restarts the context App every night so its 24-hour stop never reaches it."
  max_concurrent_runs = 1

  schedule {
    quartz_cron_expression = "0 0 4 * * ?"
    timezone_id            = "UTC"
    pause_status           = "UNPAUSED"
  }

  environment {
    environment_key = "default"
    spec {
      environment_version = "6"
      dependencies        = [local.platform_wheel]
    }
  }

  task {
    task_key        = "restart_context_app"
    environment_key = "default"
    timeout_seconds = 1500

    python_wheel_task {
      package_name = "lakehouse_platform"
      entry_point  = "lakehouse-task"
      parameters = [
        "--task", "restart_context_app",
        "--env", var.env,
        "--domain", var.domain,
        "--app-name", local.context_app_name,
        "--run-id", "{{job.run_id}}",
      ]
    }
  }
}

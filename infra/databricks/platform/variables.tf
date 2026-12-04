variable "warehouse_id" {
  description = "ID of the existing Serverless Starter Warehouse (Makefile: DATABRICKS_WAREHOUSE_ID)."
  type        = string
}

variable "domain" {
  type        = string
  description = "Data domain in snake_case (Makefile: TF_VAR_domain); names the catalogs, groups and secret scopes."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.domain))
    error_message = "domain must be lower snake_case, for example supply_chain."
  }
}

variable "project" {
  type        = string
  description = "Project name in snake_case (Makefile: TF_VAR_project); names the service principals."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.project))
    error_message = "project must be lower snake_case, for example stockout_radar."
  }
}

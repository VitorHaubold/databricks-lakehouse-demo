variable "jobs_roots" {
  type        = list(string)
  default     = []
  description = "Absolute paths of every domain's jobs repo; each holds a platform.yml (Makefile: JOBS_ROOTS, given as TF_VAR_jobs_roots)."

  validation {
    condition     = alltrue([for root in var.jobs_roots : fileexists("${root}/platform.yml")])
    error_message = "Every jobs root must hold a platform.yml."
  }
}

variable "warehouse_id" {
  type        = string
  description = "ID of the existing Serverless Starter Warehouse (Makefile: DATABRICKS_WAREHOUSE_ID)."
}

variable "extra_warehouse_principals" {
  type        = list(string)
  default     = []
  description = "Application IDs of further service principals that keep CAN_USE on the warehouse (TF_VAR_extra_warehouse_principals): the v2 robots and app until they are torn down."
}

locals {
  envs   = ["dev", "staging", "prod"]
  layers = ["bronze", "silver", "gold", "ops"]

  # Every domain's platform.yml, by domain. lakehouse.generate reads (and checks) the same files.
  domains = {
    for root in var.jobs_roots :
    yamldecode(file("${root}/platform.yml")).domain => yamldecode(file("${root}/platform.yml"))
  }
}

variable "env" {
  description = "Environment to deploy (Makefile: ENV)."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be dev, staging or prod."
  }
}

locals {
  catalog = "${var.env}_supply_chain"
  layers  = ["landing", "bronze", "silver", "gold", "ops"]
  is_dev  = var.env == "dev"
}

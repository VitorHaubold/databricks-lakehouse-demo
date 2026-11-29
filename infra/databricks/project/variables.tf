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
  # Pre-M10 schemas (stockout_radar_<layer>), kept until the restructured job has rebuilt
  # everything in the new schemas; removed in M10 Task 10.2 (DECISIONS #60).
  legacy_layers = ["landing", "bronze", "silver", "gold", "ops"]
  is_dev        = var.env == "dev"
}

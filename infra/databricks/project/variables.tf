variable "env" {
  description = "Environment to deploy (Makefile: ENV)."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be dev, staging or prod."
  }
}

variable "jobs_root" {
  description = "Folder that holds jobs/<name>/settings.yml; empty means this repository's root. The jobs repo's deploy passes its own checkout."
  type        = string
  default     = ""
}

locals {
  catalog = "${var.env}_supply_chain"
  is_dev  = var.env == "dev"
}
